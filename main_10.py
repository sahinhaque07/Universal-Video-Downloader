import os, sys
# In a windowed (no-console) Windows build, stdout/stderr/stdin are None and
# anything that prints (Kivy, yt-dlp) would crash. Point them at devnull.
for _n, _m in (("stdout", "w"), ("stderr", "w"), ("stdin", "r")):
    if getattr(sys, _n, None) is None:
        setattr(sys, _n, open(os.devnull, _m))

from kivy.lang import Builder
from kivymd.app import MDApp
from kivy.clock import Clock
from kivy.utils import get_color_from_hex
from kivy.uix.widget import Widget
from kivy.properties import NumericProperty, ListProperty, StringProperty, BooleanProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.floatlayout import FloatLayout
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle
import threading
import os
import subprocess
import re
import json
import urllib.request
from urllib.parse import urlparse, urljoin, unquote
import mimetypes
import sys
import math
import wave
import tempfile
import shutil
from array import array
from html import unescape

from kivy.factory import Factory
from kivymd.uix.boxlayout import MDBoxLayout

import yt_dlp

APP_VERSION = "1.0.0"

# Hide the black console window that would flash for every ffmpeg call on Windows
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

# ── Custom rounded progress bar ──────────────────────────────
class RoundedProgress(Widget):
    value      = NumericProperty(0)
    max_val    = NumericProperty(100)
    bar_color  = ListProperty([0.761, 0.753, 0.714, 1])
    back_color = ListProperty([0.118, 0.118, 0.110, 1])

# ── X (Twitter) logo, drawn with lines (no icon font has it) ──
class XLogo(Widget):
    color = ListProperty([1, 1, 1, 1])

# ── YouTube logo (red rounded box + white play triangle) ─────
class YouTubeLogo(Widget):
    color  = ListProperty([1, 1, 1, 1])
    cutout = ListProperty([0, 0, 0, 1])   # colour of the play triangle (= tab background)

# ── Thin dashed line (shown under the thumbnail in the Activity Log) ──
class DashedLine(Widget):
    color = ListProperty([0.761, 0.753, 0.714, 1])   # #C2C0B6
    dash  = NumericProperty(5)                        # dash length in pixels
    gap   = NumericProperty(4)                        # gap length in pixels

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self._redraw, size=self._redraw, color=self._redraw)

    def _redraw(self, *args):
        # every dash is its own small rectangle, redrawn from scratch each time
        self.canvas.clear()
        if self.width <= 0 or self.height <= 0:
            return
        y    = round(self.center_y)
        x    = self.x
        step = self.dash + self.gap
        with self.canvas:
            Color(*self.color)
            while x < self.right:
                Rectangle(pos=(x, y), size=(min(self.dash, self.right - x), 1))
                x += step

# ── Sidebar item (platform tabs + Reset) ─────────────────────
class SideItem(ButtonBehavior, FloatLayout):
    text         = StringProperty("")
    selected     = BooleanProperty(False)
    show_divider = BooleanProperty(True)
    radii        = ListProperty([0, 0, 0, 0])
    icon         = StringProperty("")
    is_x         = BooleanProperty(False)   # X has no icon-font glyph -> use XLogo
    is_yt        = BooleanProperty(False)   # YouTube -> use YouTubeLogo
    spin         = NumericProperty(0)       # icon rotation angle (used by the Reset animation)

# ── Heading used on the About / Settings pages ───────────────
class PageTitle(MDBoxLayout):
    icon = StringProperty("")
    text = StringProperty("")

# yt-dlp logger that prints nothing (errors are still raised and shown in the Activity Log)
class _SilentLogger:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass

# Raised inside a running download when the user presses Stop on the queue
class QueueStopped(Exception):
    pass


KV = '''
#:import get_color_from_hex kivy.utils.get_color_from_hex

<RoundedProgress>:
    canvas:
        Color:
            rgba: root.back_color
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [4,]
        Color:
            rgba: root.bar_color[0], root.bar_color[1], root.bar_color[2], (1 if root.value > 0 else 0)
        RoundedRectangle:
            pos: self.pos
            size: self.width * (root.value / root.max_val), self.height
            radius: [4,]

<XLogo>:
    canvas:
        Color:
            rgba: self.color
        Line:
            points: self.center_x - self.width * .42, self.center_y + self.height * .42, self.center_x + self.width * .42, self.center_y - self.height * .42
            width: max(1.0, self.width * .13)
            cap: "none"
        Line:
            points: self.center_x - self.width * .42, self.center_y - self.height * .42, self.center_x + self.width * .42, self.center_y + self.height * .42
            width: max(1.0, self.width * .07)
            cap: "none"

<YouTubeLogo>:
    canvas:
        Color:
            rgba: self.color
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [self.height * .3,]
        Color:
            rgba: self.cutout
        Triangle:
            points: self.center_x - self.width * .12, self.center_y - self.height * .25, self.center_x - self.width * .12, self.center_y + self.height * .25, self.center_x + self.width * .2, self.center_y

<SideItem>:
    size_hint_y: 1
    canvas.before:
        Color:
            rgba: get_color_from_hex("#C2C0B6") if root.selected else get_color_from_hex("#3D3D3A")
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: root.radii
    canvas.after:
        Color:
            rgba: get_color_from_hex("#C2C0B6") if root.show_divider else (0, 0, 0, 0)
        Rectangle:
            pos: self.x, self.y
            size: self.width, 1
    Label:
        id: lbl
        size_hint: None, None
        size: self.texture_size
        x: root.center_x - (sdp(38) + self.width) / 2 + sdp(38)
        pos_hint: {"center_y": .5}
        text: root.text
        bold: True
        font_size: ssp(17)
        color: get_color_from_hex("#1E1E1C") if root.selected else get_color_from_hex("#C2C0B6")
    MDIcon:
        canvas.before:
            PushMatrix
            Rotate:
                angle: -root.spin
                origin: self.center
        canvas.after:
            PopMatrix
        icon: root.icon
        opacity: 0 if (root.is_x or root.is_yt) else 1
        theme_text_color: "Custom"
        text_color: get_color_from_hex("#1E1E1C") if root.selected else get_color_from_hex("#C2C0B6")
        font_size: sdp(26)
        size_hint: None, None
        size: sdp(28), sdp(28)
        x: root.center_x - (sdp(38) + lbl.width) / 2
        pos_hint: {"center_y": .5}
    XLogo:
        opacity: 1 if root.is_x else 0
        color: get_color_from_hex("#1E1E1C") if root.selected else get_color_from_hex("#C2C0B6")
        size_hint: None, None
        size: sdp(22), sdp(22)
        x: root.center_x - (sdp(38) + lbl.width) / 2 + sdp(3)
        pos_hint: {"center_y": .5}
    YouTubeLogo:
        opacity: 1 if root.is_yt else 0
        color: get_color_from_hex("#1E1E1C") if root.selected else get_color_from_hex("#C2C0B6")
        cutout: get_color_from_hex("#C2C0B6") if root.selected else get_color_from_hex("#3D3D3A")
        size_hint: None, None
        size: sdp(28), sdp(20)
        x: root.center_x - (sdp(38) + lbl.width) / 2
        pos_hint: {"center_y": .5}

<SectionLabel@MDLabel>:
    font_style: "Caption"
    bold: True
    theme_text_color: "Custom"
    text_color: get_color_from_hex("#C2C0B6")
    font_size: ssp(16)

<FieldInput@MDTextField>:
    mode: "fill"
    font_size: ssp(17)
    radius: [10, 10, 10, 10]
    fill_color_normal: get_color_from_hex("#1E1E1C")
    fill_color_focus: get_color_from_hex("#1E1E1C")
    hint_text_color_normal: get_color_from_hex("#6E6D66")
    hint_text_color_focus: get_color_from_hex("#6E6D66")
    text_color_normal: get_color_from_hex("#C2C0B6")
    text_color_focus: get_color_from_hex("#C2C0B6")
    line_color_normal: 0, 0, 0, 0
    line_color_focus: 0, 0, 0, 0

<FlatBtn@MDRaisedButton>:
    md_bg_color: get_color_from_hex("#3D3D3A")
    text_color: get_color_from_hex("#C2C0B6")
    elevation: 0
    font_size: ssp(16)

<SubHeading@SectionLabel>:
    size_hint_y: None
    height: sdp(20)

<BodyLabel@MDLabel>:
    font_style: "Caption"
    font_size: ssp(16)
    theme_text_color: "Custom"
    text_color: get_color_from_hex("#C2C0B6")
    size_hint_y: None
    text_size: self.width, None
    height: self.texture_size[1]

<PageTitle>:
    size_hint_y: None
    height: sdp(46)
    spacing: sdp(14)
    padding: [0, 0, 0, sdp(6)]

    BoxLayout:
        size_hint: None, None
        size: sdp(52), sdp(36)
        pos_hint: {"center_y": .5}
        canvas.before:
            Color:
                rgba: get_color_from_hex("#C2C0B6")
            RoundedRectangle:
                pos: self.pos
                size: self.size
                radius: [8,]
        AnchorLayout:
            anchor_x: "center"
            anchor_y: "center"
            MDIcon:
                icon: root.icon
                theme_text_color: "Custom"
                text_color: get_color_from_hex("#262624")
                font_size: sdp(22)
                pos_hint: {"center_x": .5, "center_y": .5}

    MDLabel:
        text: root.text
        font_style: "H5"
        font_size: ssp(30)
        bold: True
        theme_text_color: "Custom"
        text_color: get_color_from_hex("#C2C0B6")
        valign: "middle"

# Same look as the Downloader card (colour + stroke)
<PageCard@MDCard>:
    orientation: "vertical"
    size_hint: .43, None
    pos_hint: {"top": 1}
    padding: [sdp(30), sdp(30), sdp(30), sdp(30)]
    spacing: sdp(16)
    radius: [24, 24, 24, 24]
    elevation: 2
    md_bg_color: get_color_from_hex("#30302E")
    canvas.after:
        Color:
            rgba: 0.459, 0.455, 0.427, 0.55
        Line:
            rounded_rectangle: self.x, self.y, self.width, self.height, 24
            width: 0.8

<AboutPage@PageCard>:
    PageTitle:
        icon: "information-outline"
        text: "ABOUT"

    ScrollView:
        do_scroll_x: False
        bar_width: sdp(4)

        MDBoxLayout:
            orientation: "vertical"
            adaptive_height: True
            spacing: sdp(10)
            padding: [0, 0, sdp(8), 0]

            SubHeading:
                text: "APPLICATION"
            BodyLabel:
                text: "Universal Video Downloader  -  Version " + app.app_version

            SubHeading:
                text: "WHAT IT DOES"
            BodyLabel:
                text: "Saves videos, audio, playlists and image posts from YouTube, Instagram, Facebook, X (Twitter) and Pinterest - and media from almost any other website through the OTHERS tab - in the quality you choose."

            SubHeading:
                text: "FEATURES"
            BodyLabel:
                text: "•  Video in the best available quality, or a specific one"
            BodyLabel:
                text: "•  Audio as MP3 or WAV (YouTube, Instagram, Facebook, X)"
            BodyLabel:
                text: "•  Playlists - downloaded newest first; songs you already have are skipped"
            BodyLabel:
                text: "•  Playlist items - download only some videos, e.g. 11-20 or last 10"
            BodyLabel:
                text: "•  Optional time range clipping"
            BodyLabel:
                text: "•  Cover art and metadata embedding"
            BodyLabel:
                text: "•  Pinterest videos and image posts"
            BodyLabel:
                text: "•  OTHERS - paste a link from any other site: video, audio, image or file"
            BodyLabel:
                text: "•  Capture - exact frames (JPG / PNG) at one or many timestamps, from any site"
            BodyLabel:
                text: "•  Queue - add links with the Add To Queue button or drag a .txt file in"

            SubHeading:
                text: "POWERED BY"
            BodyLabel:
                text: "yt-dlp  •  FFmpeg  •  Kivy / KivyMD"

            SubHeading:
                text: "NOTE"
            BodyLabel:
                text: "Only download content you own or have permission to save."

<SettingsPage@PageCard>:
    PageTitle:
        icon: "cog"
        text: "SETTINGS"

    ScrollView:
        do_scroll_x: False
        bar_width: sdp(4)

        MDBoxLayout:
            orientation: "vertical"
            adaptive_height: True
            spacing: sdp(16)
            padding: [0, 0, sdp(8), 0]

            SubHeading:
                text: "COMPLETION SOUND"
            BodyLabel:
                text: "Play a chime when the download-complete popup appears."
            MDBoxLayout:
                size_hint_y: None
                height: sdp(46)
                spacing: sdp(30)
                FlatBtn:
                    id: sound_btn
                    text: "ON"
                    size_hint: .5, 1
                    on_press: app.toggle_pref("sound")
                FlatBtn:
                    text: "Test Sound"
                    size_hint: .5, 1
                    on_press: app.play_done_sound()

            SubHeading:
                text: "EMBED THUMBNAIL (COVER ART)"
            BodyLabel:
                text: "Embed the thumbnail as cover art in downloaded audio and video files."
            MDBoxLayout:
                size_hint_y: None
                height: sdp(46)
                spacing: sdp(30)
                FlatBtn:
                    id: thumb_btn
                    text: "ON"
                    size_hint: .5, 1
                    on_press: app.toggle_pref("embed_thumbnail")
                Widget:
                    size_hint: .5, 1

            SubHeading:
                text: "ADD TO QUEUE BUTTON"
            BodyLabel:
                text: "Show the Add To Queue button and accept a dropped .txt file of links."
            MDBoxLayout:
                size_hint_y: None
                height: sdp(46)
                spacing: sdp(30)
                FlatBtn:
                    id: queue_btn
                    text: "ON"
                    size_hint: .5, 1
                    on_press: app.toggle_pref("queue_enabled")
                Widget:
                    size_hint: .5, 1

            SubHeading:
                text: "DEFAULT DOWNLOAD FOLDER"
            BodyLabel:
                id: folder_lbl
                text: ""
            MDBoxLayout:
                size_hint_y: None
                height: sdp(46)
                FlatBtn:
                    text: "Change Default Folder"
                    size_hint: 1, 1
                    on_press: app.choose_default_folder()


MDScreen:
    md_bg_color: get_color_from_hex("#262624")

    MDCard:
        id: outer_card
        orientation: "vertical"
        size_hint: .84, None
        height: self.minimum_height
        pos_hint: {"center_x": .5, "center_y": .5}
        padding: [sdp(62), sdp(30), sdp(62), sdp(40)]
        spacing: sdp(22)
        radius: [20, 20, 20, 20]
        elevation: 2
        md_bg_color: get_color_from_hex("#30302E")

        # ── App header ───────────────────────────────────────
        MDBoxLayout:
            size_hint_y: None
            height: sdp(48)
            spacing: sdp(12)

            AnchorLayout:
                size_hint: None, None
                size: sdp(54), sdp(48)
                MDIcon:
                    icon: "video"
                    theme_text_color: "Custom"
                    text_color: get_color_from_hex("#C2C0B6")
                    font_size: sdp(54)
                    pos_hint: {"center_x": .5, "center_y": .5}

            MDLabel:
                text: "UNIVERSAL VIDEO DOWNLOADER"
                font_style: "H5"
                font_size: ssp(30)
                bold: True
                theme_text_color: "Custom"
                text_color: get_color_from_hex("#C2C0B6")
                valign: "middle"

        # ── 3 columns: sidebar | downloader | activity log ──
        MDBoxLayout:
            id: main_row
            size_hint_y: None
            height: center_card.height
            spacing: sdp(40)

            # ── Sidebar ──────────────────────────────────────
            BoxLayout:
                orientation: "vertical"
                size_hint: .2, None
                height: center_card.height
                pos_hint: {"top": 1}
                canvas.after:
                    Color:
                        rgba: get_color_from_hex("#C2C0B6")
                    Line:
                        rounded_rectangle: self.x, self.y, self.width, self.height, 24
                        width: 1

                SideItem:
                    id: nav_youtube
                    is_yt: True
                    text: "YOUTUBE"
                    selected: True
                    radii: [24, 24, 0, 0]
                    on_release: app.select_platform("youtube")
                SideItem:
                    id: nav_instagram
                    icon: "instagram"
                    text: "INSTAGRAM"
                    on_release: app.select_platform("instagram")
                SideItem:
                    id: nav_facebook
                    icon: "facebook"
                    text: "FACEBOOK"
                    on_release: app.select_platform("facebook")
                SideItem:
                    id: nav_twitter
                    is_x: True
                    text: "X (TWITTER)"
                    on_release: app.select_platform("twitter")
                SideItem:
                    id: nav_pinterest
                    icon: "pinterest"
                    text: "PINTEREST"
                    on_release: app.select_platform("pinterest")
                SideItem:
                    id: nav_others
                    icon: "view-grid"
                    text: "OTHERS"
                    on_release: app.select_platform("others")
                SideItem:
                    id: nav_capture
                    icon: "camera"
                    text: "CAPTURE"
                    on_release: app.select_platform("capture")
                SideItem:
                    id: nav_about
                    icon: "information-outline"
                    text: "ABOUT"
                    on_release: app.show_page("about")
                SideItem:
                    id: nav_settings
                    icon: "cog"
                    text: "SETTINGS"
                    on_release: app.show_page("settings")
                SideItem:
                    id: nav_reset
                    icon: "restart"
                    text: "RESET"
                    show_divider: False
                    radii: [0, 0, 24, 24]
                    on_release: app.reset_all()

            # ── Downloader card ──────────────────────────────
            MDCard:
                id: center_card
                orientation: "vertical"
                padding: [sdp(30), sdp(30), sdp(30), sdp(30)]
                spacing: sdp(16)
                radius: [24, 24, 24, 24]
                elevation: 2
                md_bg_color: get_color_from_hex("#30302E")
                size_hint: .43, None
                height: self.minimum_height
                pos_hint: {"top": 1}
                canvas.after:
                    Color:
                        rgba: 0.459, 0.455, 0.427, 0.55
                    Line:
                        rounded_rectangle: self.x, self.y, self.width, self.height, 24
                        width: 0.8

                # Platform title
                MDBoxLayout:
                    size_hint_y: None
                    height: sdp(46)
                    spacing: sdp(14)
                    padding: [0, 0, 0, sdp(6)]

                    BoxLayout:
                        size_hint: None, None
                        size: sdp(52), sdp(36)
                        pos_hint: {"center_y": .5}
                        canvas.before:
                            Color:
                                rgba: app.badge_color
                            RoundedRectangle:
                                pos: self.pos
                                size: self.size
                                radius: [8,]
                        AnchorLayout:
                            anchor_x: "center"
                            anchor_y: "center"
                            MDIcon:
                                icon: app.badge_icon
                                opacity: 0 if app.badge_is_x else 1
                                theme_text_color: "Custom"
                                text_color: 1, 1, 1, 1
                                font_size: sdp(22)
                                pos_hint: {"center_x": .5, "center_y": .5}
                            XLogo:
                                opacity: 1 if app.badge_is_x else 0
                                size_hint: None, None
                                size: sdp(20), sdp(20)

                    MDLabel:
                        text: app.platform_title
                        font_style: "H5"
                        font_size: ssp(30)
                        bold: True
                        theme_text_color: "Custom"
                        text_color: get_color_from_hex("#C2C0B6")
                        valign: "middle"

                SectionLabel:
                    text: "VIDEO URL"
                    size_hint_y: None
                    height: sdp(20)

                MDBoxLayout:
                    size_hint_y: None
                    height: sdp(62)
                    spacing: sdp(8)
                    padding: [0, 0, sdp(8), 0]
                    canvas.before:
                        Color:
                            rgba: get_color_from_hex("#1E1E1C")
                        RoundedRectangle:
                            pos: self.pos
                            size: self.size
                            radius: [10, 10, 10, 10]

                    FieldInput:
                        id: url
                        hint_text: app.url_hint
                        size_hint_y: 1
                        on_text_validate: app.get_info()
                        text_color_normal: get_color_from_hex("#C2C0B6")
                        text_color_focus: get_color_from_hex("#D62929")

                    FlatBtn:
                        id: add_queue_btn
                        text: "Add To Queue"
                        size_hint: None, None
                        size: sdp(150), sdp(44)
                        pos_hint: {"center_y": .5}
                        on_press: app.add_to_queue()

                SectionLabel:
                    id: range_label
                    text: "TIME RANGE (OPTIONAL)"
                    size_hint_y: None
                    height: sdp(20)

                MDBoxLayout:
                    size_hint_y: None
                    height: sdp(62)

                    FieldInput:
                        id: time_range
                        hint_text: "e.g. 01:20 - 01:50  (leave empty for full video)"
                        size_hint_y: 1

                SectionLabel:
                    id: mode_label
                    text: "CHOOSE BETWEEN VIDEO OR AUDIO"
                    size_hint_y: None
                    height: sdp(20)

                MDBoxLayout:
                    size_hint_y: None
                    height: sdp(46)
                    spacing: sdp(30)

                    FlatBtn:
                        id: btn_video
                        size_hint: .5, 1
                        text: "Video"
                        md_bg_color: get_color_from_hex("#C2C0B6")
                        text_color: get_color_from_hex("#262624")
                        on_press: app.select_mode("video")

                    FlatBtn:
                        id: btn_audio
                        size_hint: .5, 1
                        text: "Audio"
                        on_press: app.select_mode("image" if app.platform_key == "pinterest" else "audio")

                SectionLabel:
                    id: quality_section_label
                    text: "CHOOSE QUALITY AND GET INFO"
                    size_hint_y: None
                    height: sdp(20)

                MDBoxLayout:
                    size_hint_y: None
                    height: sdp(46)
                    spacing: sdp(30)

                    FloatLayout:
                        size_hint: .5, None
                        height: sdp(46)

                        FlatBtn:
                            id: quality_btn
                            text: "Best"
                            size_hint: 1, 1
                            pos_hint: {"x": 0, "y": 0}
                            on_press: app.open_menu()

                        MDIcon:
                            icon: "chevron-down"
                            theme_text_color: "Custom"
                            text_color: quality_btn.text_color
                            font_size: sdp(22)
                            size_hint: None, None
                            size: sdp(24), sdp(24)
                            pos_hint: {"right": .93, "center_y": .5}

                    FlatBtn:
                        id: get_info_btn
                        size_hint: .5, 1
                        text: "Get Info"
                        on_press: app.get_info()

                SectionLabel:
                    text: "CHOOSE THE DOWNLOAD LOCATION"
                    size_hint_y: None
                    height: sdp(20)

                MDBoxLayout:
                    size_hint_y: None
                    height: sdp(46)
                    spacing: sdp(30)

                    FlatBtn:
                        id: path_btn
                        size_hint: .5, 1
                        text: "Downloads"
                        font_size: ssp(16)

                    FlatBtn:
                        text: "Browse"
                        size_hint: .5, 1
                        on_press: app.browse_folder()

                # STATUS + live percentage
                MDBoxLayout:
                    size_hint_y: None
                    height: sdp(18)
                    spacing: sdp(8)

                    SectionLabel:
                        text: "STATUS"
                        size_hint: None, None
                        size: sdp(62), sdp(18)

                    SectionLabel:
                        id: pct_label
                        text: ""
                        size_hint_y: None
                        height: sdp(18)

                RoundedProgress:
                    id: progress
                    size_hint_y: None
                    height: sdp(24)

                MDBoxLayout:
                    size_hint_y: None
                    height: sdp(46)

                    FlatBtn:
                        id: download_btn
                        text: "Download Video"
                        md_bg_color: get_color_from_hex("#C2C0B6")
                        text_color: get_color_from_hex("#262624")
                        size_hint: 1, 1
                        bold: True
                        on_press: app.start_download()

            # ── Activity Log card ────────────────────────────
            MDCard:
                orientation: "vertical"
                size_hint: .32, None
                height: center_card.height
                pos_hint: {"top": 1}
                padding: [sdp(30), sdp(26), sdp(30), sdp(44)]
                spacing: sdp(12)
                radius: [30, 30, 30, 30]
                elevation: 0
                md_bg_color: get_color_from_hex("#3D3D3A")
                canvas.after:
                    Color:
                        rgba: get_color_from_hex("#C2C0B6")
                    Line:
                        rounded_rectangle: self.x, self.y, self.width, self.height, 30
                        width: 1

                MDLabel:
                    text: "Activity Log"
                    font_style: "H6"
                    font_size: ssp(20)
                    bold: True
                    theme_text_color: "Custom"
                    text_color: get_color_from_hex("#C2C0B6")
                    size_hint_y: None
                    height: sdp(36)
                    padding: [sdp(8), 0]

                MDCard:
                    orientation: "vertical"
                    radius: [10, 10, 10, 10]
                    md_bg_color: get_color_from_hex("#1E1E1C")
                    elevation: 0
                    padding: sdp(14)

                    # thumbnail + dashed line: FIXED at the top, they never scroll
                    # (completely hidden while there is no thumbnail)
                    BoxLayout:
                        id: thumb_box
                        orientation: "vertical"
                        size_hint_y: None
                        spacing: sdp(12)
                        padding: [0, 0, 0, sdp(12)]
                        height: (thumb_img.height + thumb_line.height + self.spacing + self.padding[3]) if app.thumb_source else 0
                        opacity: 1 if app.thumb_source else 0
                        Image:
                            id: thumb_img
                            source: app.thumb_source
                            nocache: True
                            size_hint_y: None
                            height: (self.width / self.image_ratio) if (app.thumb_source and self.texture) else 0
                            # hide the square image and redraw the same texture with rounded corners
                            color: 1, 1, 1, 0
                            canvas.after:
                                Color:
                                    rgba: 1, 1, 1, 1
                                RoundedRectangle:
                                    texture: self.texture
                                    pos: self.pos
                                    size: self.size
                                    radius: [sdp(10),]
                        DashedLine:
                            id: thumb_line
                            size_hint_y: None
                            height: sdp(2) if app.thumb_source else 0

                    # ONLY the log text (everything under the thumbnail) scrolls
                    ScrollView:
                        id: log_scroll
                        do_scroll_x: False
                        scroll_type: ["bars", "content"]
                        # scrollbar only appears when there is log text AND it is taller than the box
                        bar_width: sdp(4) if (log.text and log.height > self.height + 1) else 0
                        # the built-in (square) bar is made invisible - it still handles dragging -
                        # and a rounded bar is drawn in exactly the same place
                        bar_color: 0, 0, 0, 0
                        bar_inactive_color: 0, 0, 0, 0
                        canvas.after:
                            Color:
                                # fully transparent while bar_width is 0 (no log text / nothing to scroll)
                                rgba: 0.761, 0.753, 0.714, (1 if self.bar_width > 0 else 0)
                            RoundedRectangle:
                                pos: self.right - self.bar_width - self.bar_margin, self.y + self.height * self.vbar[0]
                                size: (self.bar_width, self.height * self.vbar[1]) if self.bar_width > 0 else (0, 0)
                                radius: [self.bar_width / 2,]
                        # wrapper is at least as tall as the scroll area; the label is pinned to its TOP edge
                        FloatLayout:
                            id: log_wrap
                            size_hint_y: None
                            height: max(log.height, log_scroll.height)
                            MDLabel:
                                id: log
                                size_hint: None, None
                                width: log_scroll.width - sdp(12)
                                pos_hint: {"x": 0, "top": 1}
                                text: ""
                                font_style: "Caption"
                                font_size: ssp(16)
                                theme_text_color: "Custom"
                                text_color: get_color_from_hex("#C2C0B6")
                                text_size: self.width, None
                                # an empty log has height 0 (a stale texture size made the scrollbar stay after Reset)
                                height: self.texture_size[1] if self.text else 0
'''

VIDEO_QUALITIES = ["Best", "144p", "240p", "360p", "480p", "720p", "1080p", "1440p", "2160p"]
AUDIO_FORMATS   = ["MP3", "WAV"]



# Overall UI size. 1.0 = full size; lower = smaller (e.g. 0.8). Applies to all dp/sp sizes.
UI_SCALE = 0.85

def default_downloads_dir():
    """The Downloads folder of the current Windows user (e.g. C:\\Users\\HP\\Downloads)."""
    if sys.platform == "win32":
        try:                                    # real location, even if Downloads was moved
            import ctypes, uuid
            from ctypes import wintypes

            class _GUID(ctypes.Structure):
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                            ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]
            guid = _GUID.from_buffer_copy(uuid.UUID("374DE290-123F-4565-9164-39C4925E467B").bytes_le)
            buf = ctypes.c_wchar_p()
            fn = ctypes.windll.shell32.SHGetKnownFolderPath
            fn.argtypes = [ctypes.POINTER(_GUID), wintypes.DWORD, wintypes.HANDLE,
                           ctypes.POINTER(ctypes.c_wchar_p)]
            if fn(ctypes.byref(guid), 0, None, ctypes.byref(buf)) == 0 and buf.value:
                path = buf.value
                ctypes.windll.ole32.CoTaskMemFree(buf)
                return path
        except Exception:
            pass
    folder = os.path.join(os.path.expanduser("~"), "Downloads")
    try:
        os.makedirs(folder, exist_ok=True)      # create it if this PC has no Downloads folder yet
    except Exception:
        pass
    return folder


# Saved user preferences (Settings page). Stored in ~/.universal_video_downloader.json
DEFAULT_PREFS = {
    "sound":           True,
    "embed_thumbnail": True,
    "queue_enabled":   True,
    "default_folder":  "",     # empty = this PC's own Downloads folder (resolved at runtime)
    "last_folder":     "",      # last folder chosen with Browse (remembered between runs)
}
PREFS_FILE = os.path.join(os.path.expanduser("~"), ".universal_video_downloader.json")

PLATFORMS = {
    "youtube":   dict(title="YOUTUBE VIDEO DOWNLOADER",   color="#FF0000", icon="play",
                      hint="Paste YouTube video or playlist link..."),
    "instagram": dict(title="INSTAGRAM VIDEO DOWNLOADER", color="#E1306C", icon="instagram",
                      hint="Paste Instagram post / reel link..."),
    "facebook":  dict(title="FACEBOOK VIDEO DOWNLOADER",  color="#1877F2", icon="facebook",
                      hint="Paste Facebook video link..."),
    "twitter":   dict(title="X (TWITTER) VIDEO DOWNLOADER", color="#000000", icon="twitter",
                      hint="Paste X / Twitter post link..."),
    "pinterest": dict(title="PINTEREST VIDEO DOWNLOADER", color="#E60023", icon="pinterest",
                      hint="Paste Pinterest pin (video or image) link..."),
    "others":    dict(title="OTHERS MEDIA DOWNLOADER",    color="#4A8F7B", icon="view-grid",
                      hint="Paste any video, audio or image link..."),
    "capture":   dict(title="CAPTURE VIDEO FRAMES",       color="#7C4DFF", icon="camera",
                      hint="Paste a video link from any site..."),
}

# Which websites belong to which tab (a link only works in its own tab)
PLATFORM_NAMES = {
    "youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook",
    "twitter": "X (Twitter)", "pinterest": "Pinterest", "others": "Others", "capture": "Capture",
}
PLATFORM_DOMAINS = {
    "youtube":   ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "instagram": ("instagram.com", "instagr.am"),
    "facebook":  ("facebook.com", "fb.watch", "fb.com", "fb.me"),
    "twitter":   ("twitter.com", "x.com", "t.co"),
    "pinterest": ("pin.it",),          # pinterest.<any country> is matched separately
}


class App(MDApp):
    platform_title = StringProperty("YOUTUBE VIDEO DOWNLOADER")
    badge_icon     = StringProperty("play")
    badge_color    = ListProperty([1, 0, 0, 1])
    badge_is_x     = BooleanProperty(False)
    url_hint       = StringProperty("Paste YouTube video or playlist link...")
    thumb_source   = StringProperty("")      # local file of the thumbnail shown in the Activity Log ("" = none)
    app_version    = StringProperty(APP_VERSION)

    def build(self):
        from kivy.lang import global_idmap
        from kivy.metrics import dp as _dp, sp as _sp
        global_idmap["sdp"] = lambda v: _dp(v) * UI_SCALE
        global_idmap["ssp"] = lambda v: _sp(v) * UI_SCALE
        try:
            Window.minimum_width  = 1280
            Window.minimum_height = 860
        except Exception:
            pass
        self.theme_cls.theme_style     = "Dark"
        self.theme_cls.primary_palette = "Red"
        self.title = "Universal Video Downloader"
        for _name in ("logo.png", "Logo.png"):
            _logo = os.path.join(self._app_dir(), _name)
            if os.path.isfile(_logo):
                self.icon = _logo
                break
        self.ffmpeg         = self.find_ffmpeg()
        self.download_mode  = "video"
        self.info           = None   # yt-dlp info dict for a single video
        self.playlist_info  = None   # yt-dlp info dict for a playlist (flat)
        self.available_heights = None  # heights (e.g. [360, 720]) actually offered by the current video; None = unknown
        self.is_playlist    = False
        self._menu          = None
        self.image_options  = None   # Pinterest image pins: [(label, url, size_key), ...] actually available
        self._pl_total      = 0
        self._pl_idx        = 0
        self.platform_key   = "youtube"
        self._urls          = {}     # link typed in each platform tab (so tabs never show each other's link)
        self.prefs          = self._load_prefs()
        self._download_dir  = self._valid_folder(self.prefs.get("last_folder") or self.prefs.get("default_folder"))   # real path (the button shows only its name)
        self.queue_items    = []     # [{"url", "row", "status"}, ...] loaded from a text file
        self._queue_running = False
        self._queue_stop    = False
        self._thumb_token   = 0      # identifies the newest thumbnail request (older ones are ignored)
        self._thumb_early        = False   # a quick YouTube thumbnail was requested at the moment Get Info was pressed
        self._thumb_early_failed = False
        self._info_cache    = {}     # url -> yt-dlp info (pressing Get Info again on the same link is instant)
        self._mode_override    = None   # used only while the queue runs
        self._quality_override = None   # used only while the queue runs
        self.capture_format    = "jpg"  # CAPTURE tab: "jpg" or "png"
        self._capturing        = False  # a capture is running
        self._ranges           = {}     # timestamps box remembered for the CAPTURE tab / the other tabs
        self._items_mode       = False  # True while the range box is used as "PLAYLIST ITEMS"
        self._ranges_pl        = {}     # remembers the time-range text / playlist-items text separately
        root = Builder.load_string(KV)
        self._init_pages(root)
        return root

    def on_start(self):
        self._set_path(self._download_dir, remember=False)
        self._refresh_prefs_ui()
        Window.bind(on_drop_file=self._on_drop_file)            # drag & drop a .txt of links
        Clock.schedule_interval(lambda dt: self._sync_download_btn(), 0.4)

    def on_stop(self):
        # remove the temporary thumbnail file
        try:
            if self.thumb_source and os.path.exists(self.thumb_source):
                os.remove(self.thumb_source)
        except Exception:
            pass

    # ─── FFmpeg ───────────────────────────────────────────────
    @staticmethod
    def _app_dir():
        """Folder the app runs from (works for plain Python and PyInstaller builds)."""
        if getattr(sys, "frozen", False):
            return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        return os.path.dirname(os.path.abspath(__file__))

    @staticmethod
    def _ffmpeg_works(path):
        """True only if this ffmpeg actually runs (not just 'the file exists')."""
        try:
            r = subprocess.run([path, "-version"], capture_output=True, timeout=15,
                               stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
            return r.returncode == 0
        except Exception:
            return False

    def find_ffmpeg(self):
        """Find a WORKING ffmpeg: bundled with the app first, then system PATH."""
        exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        folders = [self._app_dir(),
                   os.path.dirname(os.path.abspath(sys.executable)),
                   os.getcwd()]
        candidates = []
        for f in folders:
            candidates += [os.path.join(f, "ffmpeg", exe),
                           os.path.join(f, "_internal", "ffmpeg", exe),
                           os.path.join(f, exe)]
        candidates.append(shutil.which("ffmpeg"))
        seen = set()
        for c in candidates:
            if not c:
                continue
            c = os.path.abspath(c)
            if c in seen or not os.path.isfile(c):
                continue
            seen.add(c)
            if self._ffmpeg_works(c):
                return c
        return None

    # ─── UI Helpers ───────────────────────────────────────────
    def log(self, msg):
        Clock.schedule_once(lambda dt: self._log(msg))

    # Roboto (the default font) has no ✓ ✗ ⚠ glyphs -> they showed as boxes
    _GLYPH_FIX = {"✓": "[OK]", "✗": "[X]", "⚠": "[!]", "●": "•"}

    def _log(self, msg):
        for bad, good in self._GLYPH_FIX.items():
            msg = msg.replace(bad, good)
        self.root.ids.log.text += msg + "\n"
        Clock.schedule_once(
            lambda dt: setattr(self.root.ids.log_scroll, "scroll_y", 0), 0.05
        )

    # ─── Download folder ──────────────────────────────────────
    @staticmethod
    def _valid_folder(folder):
        """Saved folder if it (or its parent) still exists, otherwise the PC's Downloads folder."""
        if folder:
            norm = os.path.normpath(folder)
            if os.path.isdir(norm) or os.path.isdir(os.path.dirname(norm)):
                return folder
        return default_downloads_dir()

    @staticmethod
    def _folder_label(folder):
        norm = os.path.normpath(folder or "")
        return os.path.basename(norm) or norm or "Downloads"

    def _get_path(self):
        return (self._download_dir or "").strip()

    def _set_path(self, folder, remember=True):
        """Remember the real folder; the button shows only its name (e.g. Downloads).
        remember=True also saves it as the last used folder for the next start."""
        self._download_dir = folder
        self.root.ids.path_btn.text = self._folder_label(folder)
        if remember and folder and self.prefs.get("last_folder") != folder:
            self.prefs["last_folder"] = folder
            self._save_prefs()

    # ─── Platform sidebar ─────────────────────────────────────
    def select_platform(self, key):
        self.show_page("downloader")
        changed = (key != self.platform_key)
        if changed:
            ids = self.root.ids
            self._set_items_mode(False)                    # playlist items belong to the old link
            self._urls[self.platform_key] = ids.url.text   # remember this tab's link
            ids.url.text = self._urls.get(key, "")         # show only this tab's own link
            if self.platform_key == "capture" or key == "capture":
                slot = lambda k: "capture" if k == "capture" else "other"
                self._ranges[slot(self.platform_key)] = ids.time_range.text
                ids.time_range.text = self._ranges.get(slot(key), "")
            # fetched info belongs to the previous link -> forget it
            # (not while the queue is running - it is using that info)
            if not self._queue_running:
                self.info              = None
                self.playlist_info     = None
                self.is_playlist       = False
                self.available_heights = None
                self.image_options     = None
                self._clear_thumb()
                ids.download_btn.text  = self._download_label()
        self.platform_key = key
        p = PLATFORMS[key]
        self.platform_title = p["title"]
        self.badge_icon     = p["icon"]
        self.badge_color    = get_color_from_hex(p["color"])
        self.badge_is_x     = (key == "twitter")
        self.url_hint       = p["hint"]
        for k in PLATFORMS:
            getattr(self.root.ids, f"nav_{k}").selected = (k == key)
        # Pinterest has videos and image posts -> its 2nd mode button is "Image" (no audio)
        is_pin = (key == "pinterest")
        is_cap = (key == "capture")
        ids = self.root.ids
        ids.btn_video.text  = "JPG" if is_cap else "Video"
        ids.btn_audio.text  = "PNG" if is_cap else ("Image" if is_pin else "Audio")
        if is_cap:
            ids.mode_label.text = "CHOOSE IMAGE FORMAT (JPG OR PNG)"
        else:
            ids.mode_label.text = "CHOOSE BETWEEN VIDEO OR IMAGE" if is_pin else "CHOOSE BETWEEN VIDEO OR AUDIO"
        self._apply_range_labels()
        self._apply_queue_pref()                    # Add To Queue is hidden in the CAPTURE tab
        if is_cap:
            if changed or self.download_mode != "capture":
                self.select_mode("audio" if self.capture_format == "png" else "video")
        elif self.download_mode == "capture":       # leaving the CAPTURE tab
            self.download_mode = "video"
            self.select_mode("video")
        elif self.download_mode == "direct" and (changed or key != "others"):   # direct files only exist in OTHERS
            self.download_mode = "video"
            self.select_mode("video")
        elif (is_pin and self.download_mode == "audio") or (not is_pin and self.download_mode == "image"):
            self.select_mode("video")
        elif changed:
            self.select_mode(self.download_mode)    # reset quality/format for the new tab

    # ─── About / Settings pages ───────────────────────────────
    def _init_pages(self, root):
        """Create the About / Settings cards once. They are swapped into the
        same slot as the Downloader card (center_card) by show_page()."""
        center = root.ids.center_card
        self._page_widget  = center
        self.about_page    = Factory.AboutPage()
        self.settings_page = Factory.SettingsPage()
        for page in (self.about_page, self.settings_page):
            page.height = center.height
            center.bind(height=lambda inst, h, p=page: setattr(p, "height", h))

    def show_page(self, key):
        """key: 'downloader' | 'about' | 'settings'"""
        ids = self.root.ids
        target = {"downloader": ids.center_card,
                  "about":      self.about_page,
                  "settings":   self.settings_page}[key]
        if target is not self._page_widget:
            row = ids.main_row
            idx = row.children.index(self._page_widget)
            row.remove_widget(self._page_widget)
            row.add_widget(target, index=idx)
            self._page_widget = target
        ids.nav_about.selected    = (key == "about")
        ids.nav_settings.selected = (key == "settings")
        if key != "downloader":
            for k in PLATFORMS:
                getattr(ids, f"nav_{k}").selected = False

    def set_status(self, msg):
        self.log(f"• {msg}")

    def _download_label(self):
        if self.download_mode == "direct":
            kind = (self.info or {}).get("_direct_kind")
            return {"image": "Download Image", "audio": "Download Audio",
                    "video": "Download Video"}.get(kind, "Download File")
        return {"audio": "Download Audio", "image": "Download Image",
                "capture": "Capture Frames"}.get(self.download_mode, "Download Video")

    def set_progress(self, val):
        def _update(dt):
            self.root.ids.progress.value = val
            if val <= 0:
                self.root.ids.pct_label.text = ""
            else:
                self.root.ids.pct_label.text = f"  {int(val)}%"
        Clock.schedule_once(_update)

    # ─── Detect playlist ──────────────────────────────────────
    def _is_playlist_url(self, url):
        return "playlist" in url or ("list=" in url and "watch" not in url)

    # Mode / quality / time range as seen by the download code.
    # Normally they come from the UI; while the queue runs they are set per link.
    def _mode(self):
        return self._mode_override or self.download_mode

    def _quality_text(self):
        return self._quality_override or self.root.ids.quality_btn.text.strip()

    def _apply_range_labels(self):
        """Label + hint of the box under the link: time range / timestamps / playlist items."""
        ids = self.root.ids
        if self.platform_key == "capture":
            ids.range_label.text     = "TIMESTAMPS (SEPARATE WITH COMMAS)"
            ids.time_range.hint_text = "e.g. 00:45, 01:20, 1:02:10.5  (one frame per timestamp)"
        elif self._items_mode:
            ids.range_label.text     = "PLAYLIST ITEMS (OPTIONAL)"
            ids.time_range.hint_text = "e.g. 11-20  |  last 10  |  skip 10  (empty = all new videos)"
        else:
            ids.range_label.text     = "TIME RANGE (OPTIONAL)"
            ids.time_range.hint_text = "e.g. 01:20 - 01:50  (leave empty for full video)"

    def _set_items_mode(self, on):
        """For a playlist link the box under the link selects playlist items instead of a time range."""
        on = bool(on) and self.platform_key != "capture"
        if on == self._items_mode:
            return
        ids = self.root.ids
        self._ranges_pl["items" if not on else "time"] = ids.time_range.text
        self._items_mode = on
        ids.time_range.text = self._ranges_pl.get("items" if on else "time", "")
        self._apply_range_labels()

    def _items_text(self):
        return "" if (self._queue_running or not self._items_mode) else self.root.ids.time_range.text

    @staticmethod
    def _parse_items(spec, total):
        """'11-20', 'last 10', 'skip 10', 'first 5', '3, 5, 8-12' -> sorted 1-based positions ('' = all)."""
        text = (spec or "").strip().lower()
        if not text:
            return list(range(1, total + 1))
        picked = set()
        usage = "Playlist items: use e.g. 11-20, last 10, skip 10, first 5 or 3, 5, 8-12"
        for part in re.split(r"[,;]", text):
            part = part.strip()
            if not part:
                continue
            m = re.fullmatch(r"(?:last|latest|newest)\s*(\d+)", part)
            if m:
                picked.update(range(max(1, total - int(m.group(1)) + 1), total + 1))
                continue
            m = re.fullmatch(r"(?:skip|after)\s*(\d+)", part)
            if m:
                picked.update(range(int(m.group(1)) + 1, total + 1))
                continue
            m = re.fullmatch(r"(?:first|top|oldest)\s*(\d+)", part)
            if m:
                picked.update(range(1, min(int(m.group(1)), total) + 1))
                continue
            m = re.fullmatch(r"(\d*)\s*(?:-|–|to)\s*(\d*)", part)
            if m and (m.group(1) or m.group(2)):
                a = int(m.group(1)) if m.group(1) else 1
                b = int(m.group(2)) if m.group(2) else total
                if a > b:
                    raise ValueError(f"Playlist items: '{part}' - start is bigger than end")
                picked.update(range(max(a, 1), min(b, total) + 1))
                continue
            if part.isdigit():
                picked.add(int(part))
                continue
            raise ValueError(usage)
        picked = {n for n in picked if 1 <= n <= total}
        if not picked:
            raise ValueError(f"Playlist items: nothing matches - this playlist has {total} video(s)")
        return sorted(picked)

    def _range_text(self):
        # the time range box applies to single downloads only, not to the queue
        return "" if self._queue_running else self.root.ids.time_range.text

    # ─── Mode Toggle ──────────────────────────────────────────
    def select_mode(self, mode):
        if self.platform_key == "capture":
            # in the CAPTURE tab the two mode buttons are the image format: JPG / PNG
            fmt = "png" if mode in ("audio", "png") else "jpg"
            self.capture_format = fmt
            self.download_mode  = "capture"

            def _upd_cap(dt):
                ids = self.root.ids
                on  = (get_color_from_hex("#C2C0B6"), get_color_from_hex("#262624"))
                off = (get_color_from_hex("#3D3D3A"), get_color_from_hex("#C2C0B6"))
                jb, pb = (on, off) if fmt == "jpg" else (off, on)
                ids.btn_video.md_bg_color, ids.btn_video.text_color = jb
                ids.btn_audio.md_bg_color, ids.btn_audio.text_color = pb
                ids.quality_section_label.text = "CHOOSE FRAME QUALITY AND GET INFO"
                if ids.quality_btn.text not in VIDEO_QUALITIES:     # keep a valid choice when only the format changes
                    ids.quality_btn.text        = "Best"
                    ids.quality_btn.md_bg_color = off[0]
                    ids.quality_btn.text_color  = off[1]
                ids.download_btn.text = "Capture Frames"
            Clock.schedule_once(_upd_cap)
            return
        if mode == "direct":
            # OTHERS tab, link is a plain file (image / document / ...): no video/audio choice
            self.download_mode = "direct"

            def _upd_direct(dt):
                ids = self.root.ids
                off = (get_color_from_hex("#3D3D3A"), get_color_from_hex("#C2C0B6"))
                ids.btn_video.md_bg_color, ids.btn_video.text_color = off
                ids.btn_audio.md_bg_color, ids.btn_audio.text_color = off
                ids.quality_section_label.text = "DIRECT FILE - ORIGINAL QUALITY"
                ids.quality_btn.text           = "Original"
                ids.quality_btn.md_bg_color    = off[0]
                ids.quality_btn.text_color     = off[1]
                ids.download_btn.text          = self._download_label()
            Clock.schedule_once(_upd_direct)
            return
        if mode == "audio" and self.platform_key == "pinterest":
            self.set_status("Pinterest has videos and image posts only - no audio")
            return
        if mode == "image" and self.platform_key != "pinterest":
            return
        self.download_mode = mode
        if self.info and self.info.get("_is_direct") and mode in ("video", "audio"):
            self.log("This link is a plain file - Video / Audio choice does not apply")
            self.download_mode = "direct"
            return
        active_bg    = get_color_from_hex("#C2C0B6")
        inactive_bg  = get_color_from_hex("#3D3D3A")
        active_txt   = get_color_from_hex("#262624")
        inactive_txt = get_color_from_hex("#C2C0B6")

        def _update(dt):
            ids = self.root.ids
            ids.quality_btn.md_bg_color = inactive_bg
            ids.quality_btn.text_color  = inactive_txt
            if mode == "video":
                ids.btn_video.md_bg_color      = active_bg
                ids.btn_video.text_color       = active_txt
                ids.btn_audio.md_bg_color      = inactive_bg
                ids.btn_audio.text_color       = inactive_txt
                ids.quality_section_label.text = "CHOOSE QUALITY AND GET INFO"
                ids.quality_btn.text           = "Best"
                ids.download_btn.text          = "Download Video"
            else:
                ids.btn_audio.md_bg_color      = active_bg
                ids.btn_audio.text_color       = active_txt
                ids.btn_video.md_bg_color      = inactive_bg
                ids.btn_video.text_color       = inactive_txt
                if mode == "image":
                    ids.quality_section_label.text = "CHOOSE IMAGE SIZE AND GET INFO"
                    ids.quality_btn.text           = "Original"
                    ids.download_btn.text          = "Download Image"
                else:
                    ids.quality_section_label.text = "CHOOSE FORMAT AND GET INFO"
                    ids.quality_btn.text           = "MP3"
                    ids.download_btn.text          = "Download Audio"
        Clock.schedule_once(_update)

    # ─── Dropdown ─────────────────────────────────────────────
    def open_menu(self):
        from kivymd.uix.menu import MDDropdownMenu
        if self.download_mode == "direct":
            self.set_status("Direct files are saved in their original quality")
            return
        if self.download_mode in ("video", "capture"):
            if self.available_heights is None:
                items = VIDEO_QUALITIES   # nothing fetched yet (or playlist) -> generic list
            else:
                # only the qualities this particular video really has, highest first
                items = ["Best"] + [f"{h}p" for h in sorted(self.available_heights, reverse=True)]
        elif self.download_mode == "image":
            # sizes this particular pin really has (before Get Info: generic list)
            items = [o[0] for o in self.image_options] if self.image_options \
                    else ["Original", "736px", "564px", "474px", "236px"]
        else:
            items = AUDIO_FORMATS
        menu_items = [
            {
                "text": q,
                "halign": "center",
                "theme_text_color": "Custom",
                "text_color": get_color_from_hex("#C2C0B6"),
                "on_release": lambda x=q: self.set_quality(x),
            }
            for q in items
        ]
        if self._menu:
            self._menu.dismiss()
        self._menu = MDDropdownMenu(
            caller=self.root.ids.quality_btn,
            items=menu_items,
            width_mult=4 if self.download_mode == "image" else 3,
            background_color=get_color_from_hex("#1E1E1C"),
        )
        Clock.schedule_once(lambda dt: self._menu.open(), 0.05)

    def set_quality(self, q):
        def _update(dt):
            btn = self.root.ids.quality_btn
            btn.text        = q
            btn.md_bg_color = get_color_from_hex("#C2C0B6")
            btn.text_color  = get_color_from_hex("#262624")
        Clock.schedule_once(_update)
        if self._menu:
            self._menu.dismiss()

    # ─── yt-dlp helpers ─────────────────────────────────────
    def _base_ydl_opts(self):
        opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "logger": _SilentLogger(),
        }
        if self.ffmpeg:
            d = os.path.dirname(self.ffmpeg)
            probe = "ffprobe.exe" if os.name == "nt" else "ffprobe"
            # Point yt-dlp at the folder only if ffprobe is there too; otherwise let
            # yt-dlp find ffmpeg + ffprobe itself on PATH.
            if d and os.path.isfile(os.path.join(d, probe)):
                opts["ffmpeg_location"] = d
        return opts

    def _extract_info(self, url, download=False, extra_opts=None):
        opts = self._base_ydl_opts()
        if extra_opts:
            opts.update(extra_opts)
        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(url, download=download)

    def _ytdlp_progress_hook(self, d):
        if self._queue_stop:
            raise QueueStopped("Stopped by user")
        if d.get('status') != 'downloading':
            return
        total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
        downloaded = d.get('downloaded_bytes', 0)
        file_pct = (downloaded / total * 100) if total else 0
        if self._pl_total > 0:
            base    = (self._pl_idx - 1) / self._pl_total * 100
            overall = base + (file_pct / self._pl_total)
            self.set_progress(overall)
        else:
            self.set_progress(file_pct)

    @staticmethod
    def _heights_from_info(info):
        """Real video heights offered by this video (works for separate
        video-only streams AND combined video+audio streams, e.g. Facebook)."""
        hs = {
            int(f["height"]) for f in (info.get("formats") or [])
            if f.get("height")
            and f.get("vcodec") != "none"
            and f.get("ext") != "mhtml"
        }
        if not hs and info.get("height"):
            hs.add(int(info["height"]))
        return sorted(hs)

    def _parse_range(self, text):
        """'01:20 - 01:50' or '1:02:10 - 1:05:00' -> (start_sec, end_sec) or None"""
        text = (text or "").strip()
        if not text:
            return None
        parts = re.split(r'\s*[-–—]\s*', text)
        if len(parts) != 2:
            raise Exception("Invalid range. Use format 01:20 - 01:50")

        def to_sec(s):
            sec = 0
            for n in s.strip().split(':'):
                sec = sec * 60 + int(n)
            return sec

        try:
            start, end = to_sec(parts[0]), to_sec(parts[1])
        except ValueError:
            raise Exception("Invalid range. Use format 01:20 - 01:50")
        if end <= start:
            raise Exception("Range end must be after range start")
        if not self.ffmpeg:
            raise Exception("FFmpeg is required to download a time range")
        return (start, end)

    def _ytdlp_download(self, url, format_selector, outtmpl, time_range=None, extra_opts=None):
        """Download a single format stream and return the resulting file path."""
        opts = self._base_ydl_opts()
        opts.update({
            "format": format_selector,
            "outtmpl": outtmpl,
            "progress_hooks": [self._ytdlp_progress_hook],
        })
        if time_range:
            from yt_dlp.utils import download_range_func
            opts["download_ranges"] = download_range_func(None, [time_range])
            opts["force_keyframes_at_cuts"] = True
        if extra_opts:
            opts.update(extra_opts)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            rd = info.get("requested_downloads") or []
            if rd and rd[0].get("filepath"):
                return rd[0]["filepath"]
            return ydl.prepare_filename(info)

    @staticmethod
    def _video_url_for(info_or_id):
        """Accepts a yt-dlp info dict, a flat playlist entry dict, or a raw id/url."""
        if isinstance(info_or_id, dict):
            if info_or_id.get("webpage_url"):
                return info_or_id["webpage_url"]
            if info_or_id.get("id"):
                return f"https://www.youtube.com/watch?v={info_or_id['id']}"
            if info_or_id.get("url"):
                return info_or_id["url"]
        return info_or_id

    @staticmethod
    def _extract_video_id(info_or_url):
        """Best-effort extraction of a canonical YouTube video ID from a yt-dlp
        info/entry dict OR a plain URL/id string. This is used as the stable
        key for the download-history file, since raw URLs can differ
        (www vs non-www, extra tracking params, list=/index= appended when a
        video is seen inside a playlist, etc.) even when they point at the
        exact same video."""
        if isinstance(info_or_url, dict):
            if info_or_url.get("id"):
                return info_or_url["id"]
            info_or_url = info_or_url.get("webpage_url") or info_or_url.get("url") or ""
        if not info_or_url:
            return None
        m = re.search(r'(?:v=|/shorts/|youtu\.be/)([A-Za-z0-9_-]{6,})', info_or_url)
        if m:
            return m.group(1)
        # Already looks like a bare video id (no scheme/slashes)
        if re.fullmatch(r'[A-Za-z0-9_-]{6,20}', info_or_url):
            return info_or_url
        return None

    # ─── Pinterest helpers (videos + image posts) ─────────────
    _BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

    @staticmethod
    def _is_pinterest_url(url):
        return bool(re.search(r'pinterest\.[a-z.]+/|pin\.it/', url, re.I))

    def _pinterest_image_info(self, url):
        """Fallback for image pins (yt-dlp only handles video pins): read the
        page's og:image / og:title and build a minimal info dict."""
        req = urllib.request.Request(url, headers={"User-Agent": self._BROWSER_UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            final_url = r.geturl()
            page = r.read(2_000_000).decode("utf-8", "ignore")

        def _meta(prop):
            for pat in (rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]*content=["\']([^"\']+)',
                        rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']{prop}["\']'):
                m = re.search(pat, page, re.I)
                if m:
                    return unescape(m.group(1))
            return None

        img = _meta("og:image")
        if not img:
            raise Exception("No downloadable video or image found in this Pinterest link")
        original = re.sub(r'(i\.pinimg\.com)/\d+x[^/]*/', r'\1/originals/', img, count=1)
        pin_id = re.search(r'/pin/(\d+)', final_url)
        return {
            "id":          pin_id.group(1) if pin_id else None,
            "title":       _meta("og:title") or "",
            "uploader":    "",
            "webpage_url": final_url,
            "thumbnail":   img,
            "_is_image":   True,
            "_image_urls": [original, img] if original != img else [img],
        }

    def _fetch_pinterest_info(self, url):
        info = None
        try:
            info = self._extract_info(url, download=False)
        except Exception:
            self.log("Not a video pin - checking for an image post…")
        if info and (info.get("formats") or info.get("url")):
            info["_is_pinterest"] = True
            return info
        return self._pinterest_image_info(url)

    # Pinterest serves the same image at several widths (folder name in the URL)
    _PIN_SIZES = [("originals", "Original"), ("736x", "736px"), ("564x", "564px"),
                  ("474x", "474px"), ("236x", "236px")]

    @staticmethod
    def _pin_size_url(img, key):
        return re.sub(r'(i\.pinimg\.com)/[^/]+/', rf'\1/{key}/', img, count=1)

    def _probe_image(self, url):
        """None = this size does not exist; (w, h) = it exists ((0, 0) if size unreadable)."""
        try:
            req = urllib.request.Request(url, headers={"User-Agent": self._BROWSER_UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                data = r.read(262144)
        except Exception:
            return None
        try:
            from PIL import Image
            from io import BytesIO
            w, h = Image.open(BytesIO(data)).size
            return (w, h)
        except Exception:
            return (0, 0)

    def _probe_image_options(self, info):
        """Return [(label, url, size_key), ...] for the sizes that really exist, best first."""
        img = info.get("thumbnail") or (info.get("_image_urls") or [None])[-1]
        options = []
        if img and "i.pinimg.com" in img:
            for key, label in self._PIN_SIZES:
                url = self._pin_size_url(img, key)
                res = self._probe_image(url)
                if res is None:
                    continue
                w, h = res
                if key == "originals":
                    text = f"Original ({w}x{h})" if w else "Original"
                else:
                    text = f"{w}x{h}" if w else label
                options.append((text, url, key))
        if not options:
            options.append(("Original", (info.get("_image_urls") or [img])[0], "originals"))
        return options

    @staticmethod
    def _pin_title(info):
        t = re.sub(r'[^\w\s-]', '', info.get("title") or "").strip()[:100]
        return t or f"pinterest_{info.get('id') or 'pin'}"

    # ═════════════════════════════════════════════════════════
    #  OTHERS  -  a link from any site that has no tab of its own
    #  1) plain file (image / document / audio / video)  -> saved exactly as it is
    #  2) a page or stream yt-dlp understands (1000+ sites) -> Video / Audio, quality, time range
    #  3) anything else -> the page is scanned for og:video / <video> / og:image ...
    # ═════════════════════════════════════════════════════════
    _IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff",
                   ".svg", ".ico", ".avif", ".heic")
    _VIDEO_EXTS = (".mp4", ".webm", ".mkv", ".mov", ".avi", ".flv", ".m4v", ".3gp",
                   ".wmv", ".mpg", ".mpeg")
    _AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".flac", ".wma")
    _FILE_EXTS  = (".pdf", ".zip", ".rar", ".7z", ".tar", ".gz", ".doc", ".docx", ".xls",
                   ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".epub", ".json")
    _DIRECT_LABELS  = {"image": "Image", "video": "Video file", "audio": "Audio file", "file": "File"}
    _DEFAULT_EXT    = {"image": ".jpg", "video": ".mp4", "audio": ".mp3", "file": ".bin"}

    @staticmethod
    def _fmt_size(n):
        try:
            n = float(n)
        except (TypeError, ValueError):
            return ""
        if n <= 0:
            return ""
        for unit in ("B", "KB", "MB", "GB"):
            if n < 1024 or unit == "GB":
                return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
            n /= 1024

    @staticmethod
    def _name_from_url(url):
        parts = urlparse(url)
        name  = unquote(os.path.basename(parts.path.rstrip("/")))
        return name or (parts.hostname or "download")

    @staticmethod
    def _safe_filename(name):
        return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "").strip(" .")

    def _kind_from_ext(self, text):
        """'image' | 'video' | 'audio' | 'file' | None from a file name or URL."""
        if not text:
            return None
        path = urlparse(text).path if "://" in text else text
        ext  = os.path.splitext(path.lower())[1]
        if ext in self._IMAGE_EXTS: return "image"
        if ext in self._VIDEO_EXTS: return "video"
        if ext in self._AUDIO_EXTS: return "audio"
        if ext in self._FILE_EXTS:  return "file"
        return None

    @staticmethod
    def _kind_from_ctype(ctype):
        """'image' | 'video' | 'audio' | 'page' | 'text' | 'file' | None from a Content-Type."""
        c = (ctype or "").split(";")[0].strip().lower()
        if not c:
            return None
        if c.startswith("image/"): return "image"
        if c.startswith("video/"): return "video"
        if c.startswith("audio/"): return "audio"
        if c in ("text/html", "application/xhtml+xml", "application/vnd.apple.mpegurl",
                 "application/x-mpegurl", "application/dash+xml"):
            return "page"                    # web page or stream manifest -> yt-dlp
        if c.startswith("text/") or c in ("application/json", "application/xml"):
            return "text"
        return "file"

    def _probe_url(self, url, referer=None):
        """Ask the server what is behind a link. -> dict(url, ctype, size, name) or None."""
        headers = {"User-Agent": self._BROWSER_UA, "Accept": "*/*"}
        if referer:
            headers["Referer"] = referer
        for method, extra in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
            try:
                req = urllib.request.Request(url, headers={**headers, **extra}, method=method)
                with urllib.request.urlopen(req, timeout=15) as r:
                    ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                    size  = 0
                    cr = r.headers.get("Content-Range") or ""
                    if "/" in cr and cr.rsplit("/", 1)[1].isdigit():
                        size = int(cr.rsplit("/", 1)[1])
                    elif (r.headers.get("Content-Length") or "").isdigit():
                        size = int(r.headers["Content-Length"])
                    try:
                        name = r.headers.get_filename() or ""
                    except Exception:
                        name = ""
                    return {"url": r.geturl(), "ctype": ctype, "size": size, "name": name}
            except Exception:
                continue
        return None

    def _make_direct_info(self, url, kind, probe, title=None, thumb=None):
        """Info dict for a link that is saved as a plain file."""
        probe = probe or {}
        name  = probe.get("name") or self._name_from_url(url)
        ext   = os.path.splitext(name)[1].lower()
        if not ext or len(ext) > 6:
            ext = mimetypes.guess_extension(probe.get("ctype") or "") or self._DEFAULT_EXT.get(kind, ".bin")
            if ext in (".jpe", ".jpeg"):
                ext = ".jpg"
        stem  = self._safe_filename(title) if title else self._safe_filename(os.path.splitext(name)[0])
        stem  = (stem or "download")[:150]
        size  = probe.get("size") or 0
        parts = urlparse(url)
        if thumb is None and kind == "image" and ext not in (".svg", ".ico", ".heic") and size <= 7_000_000:
            thumb = url
        return {
            "id":            None,
            "title":         title or os.path.splitext(name)[0] or "download",
            "uploader":      "",
            "webpage_url":   url,
            "thumbnail":     thumb,
            "_is_direct":    True,
            "_direct_kind":  kind,
            "_direct_name":  stem + ext,
            "_direct_size":  size,
            "_direct_urls":  [url],
            "_referer":      f"{parts.scheme}://{parts.hostname}/" if parts.hostname else None,
        }

    def _ytdlp_other_info(self, url):
        """yt-dlp info for a page / stream / media link (first video if the page has several)."""
        info = self._extract_info(url, download=False)
        if info.get("_type") in ("playlist", "multi_video"):
            entries = [e for e in (info.get("entries") or []) if e]
            if not entries:
                raise Exception("no media found")
            if len(entries) > 1:
                self.log(f"This page has {len(entries)} videos - using the first one")
            first = entries[0]
            if not (first.get("formats") or first.get("url")):
                first = self._extract_info(first.get("webpage_url") or first.get("url"), download=False)
            info = first
        if not (info.get("formats") or info.get("url")):
            raise Exception("no media found")
        info["webpage_url"] = info.get("webpage_url") or url
        info["title"]       = info.get("title") or self._name_from_url(url)
        info["_is_other"]   = True
        return info

    @staticmethod
    def _html_meta(page, prop):
        p = re.escape(prop)
        for pat in (rf"""<meta[^>]+(?:property|name)=["']{p}["'][^>]*content=["']([^"']+)""",
                    rf"""<meta[^>]+content=["']([^"']+)["'][^>]*(?:property|name)=["']{p}["']"""):
            m = re.search(pat, page, re.I)
            if m:
                return unescape(m.group(1)).strip()
        return None

    def _scrape_media(self, url):
        """Last resort: scan the page for a video / audio / image and return a direct-file info."""
        req = urllib.request.Request(url, headers={"User-Agent": self._BROWSER_UA,
                                                   "Accept-Language": "en-US,en;q=0.9"})
        with urllib.request.urlopen(req, timeout=20) as r:
            final = r.geturl()
            page  = r.read(3_000_000).decode("utf-8", "ignore")

        videos, audios, images, fallback_imgs = [], [], [], []

        def add(lst, u):
            if not u:
                return
            u = urljoin(final, unescape(u.strip()))
            if u.startswith(("http://", "https://")) and u not in lst:
                lst.append(u)

        for prop in ("og:video:secure_url", "og:video:url", "og:video", "twitter:player:stream"):
            add(videos, self._html_meta(page, prop))
        for prop in ("og:audio:secure_url", "og:audio:url", "og:audio"):
            add(audios, self._html_meta(page, prop))
        for prop in ("og:image:secure_url", "og:image:url", "og:image", "twitter:image", "twitter:image:src"):
            add(images, self._html_meta(page, prop))
        junk = re.compile(r'sprite|icon|logo|pixel|tracking|spacer|blank|avatar|emoji', re.I)
        for m in re.finditer(r'<(video|audio|source|img)\b[^>]*>', page, re.I):
            tag   = m.group(1).lower()
            attrs = {k.lower(): v for k, v in re.findall(r"""([\w:-]+)\s*=\s*["']([^"']*)["']""", m.group(0))}
            src   = attrs.get("src") or attrs.get("data-src")
            if not src or src.startswith(("data:", "blob:")):
                continue
            if tag == "video":
                add(videos, src)
            elif tag == "audio":
                add(audios, src)
            elif tag == "source":
                t = (attrs.get("type") or "").lower()
                if t.startswith("video/"):   add(videos, src)
                elif t.startswith("audio/"): add(audios, src)
            elif tag == "img" and len(fallback_imgs) < 8 and not junk.search(src):
                add(fallback_imgs, src)

        title = self._html_meta(page, "og:title")
        if not title:
            m = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
            title = re.sub(r"\s+", " ", unescape(m.group(1))).strip() if m else ""
        title = title[:150] or None
        parts   = urlparse(final)
        referer = f"{parts.scheme}://{parts.hostname}/" if parts.hostname else None

        for cands, want in ((videos, "video"), (audios, "audio"), (images, "image"), (fallback_imgs, "image")):
            for u in cands[:4]:
                pr = self._probe_url(u, referer=referer)
                if not pr:
                    continue
                k = self._kind_from_ctype(pr["ctype"])
                if k in (None, "file", "text"):
                    k = self._kind_from_ext(pr["url"]) or k
                if k == want:
                    info = self._make_direct_info(pr["url"], want, pr, title=title,
                                                  thumb=(images[0] if images else None) if want != "image" else None)
                    info["_referer"] = referer
                    info["webpage_url"] = final
                    return info
        raise Exception("no media found")

    def _fetch_other_info(self, url):
        """Work out what an OTHERS link is and return an info dict for it."""
        url   = self._capture_url(url)
        probe = self._probe_url(url)
        final = probe["url"] if probe else url
        kind  = self._kind_from_ctype(probe["ctype"]) if probe else None
        ext_kind = self._kind_from_ext(final) or (self._kind_from_ext(probe.get("name")) if probe else None)
        if kind in (None, "file", "text") and ext_kind:      # no / vague Content-Type -> trust the extension
            kind = ext_kind
        if kind == "text":
            kind = "file"

        if kind in ("image", "file"):                         # plain file -> save it as it is
            return self._make_direct_info(final, kind, probe)

        err = serr = ""
        try:                                                  # page, stream or media file -> yt-dlp
            return self._ytdlp_other_info(url)
        except Exception as e:
            err = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "").strip()
        if kind in ("video", "audio"):                        # a media file yt-dlp could not open
            return self._make_direct_info(final, kind, probe)
        try:                                                  # last resort: look inside the page
            return self._scrape_media(url)
        except Exception as e:
            serr = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).strip()
        msg = "No downloadable media found on this link"
        clue = next((x for x in (err, serr) if x and "Unsupported URL" not in x and x != "no media found"), "")
        if clue:
            msg += f" ({clue[:160]})"
        raise Exception(msg)

    def _download_other_video(self, path, info, show_dialog=True):
        """OTHERS: video through yt-dlp in one go (works for streams with or without audio)."""
        quality = self._quality_text()
        try:
            height = int(quality.replace("p", ""))
        except ValueError:
            height, quality = None, "Best"
        video_url  = self._video_url_for(info)
        title      = re.sub(r"[^\w\s-]", "", info.get("title") or "").strip()[:100] or "video"
        time_range = self._parse_range(self._range_text())
        if height:
            selector = f"bestvideo*[height<={height}]+bestaudio/best[height<={height}]/best"
        else:
            selector = "bestvideo*+bestaudio/best"

        self.set_status(f"Downloading video ({quality})…")
        self.set_progress(0)
        template = os.path.join(path, f"{title}.%(ext)s")
        out = self._ytdlp_download(video_url, selector, template, time_range,
                                   extra_opts={"merge_output_format": "mp4"})
        self.set_progress(100)
        self.set_status("Download complete ✓")
        self.log(f"Saved : {out}")
        if show_dialog:
            Clock.schedule_once(lambda dt: self._show_done_dialog("video", quality, path), 0.3)
            Clock.schedule_once(lambda dt: setattr(self.root.ids.pct_label, "text", ""), 0.4)

    def _download_direct(self, path, info, show_dialog=True):
        """OTHERS: save a plain file (image / audio / video / document) exactly as it is."""
        kind = info.get("_direct_kind", "file")
        self.set_status(f"Downloading {kind}…")
        self.set_progress(0)
        dest     = self._unique_path(os.path.join(path, info.get("_direct_name") or "download"))
        referer  = info.get("_referer")
        out, last_err = None, None
        for u in (info.get("_direct_urls") or [info.get("webpage_url")]):
            try:
                self._http_download(u, dest, referer=referer)
                if os.path.getsize(dest) == 0:
                    raise Exception("the server sent an empty file")
                out = dest
                break
            except Exception as e:
                last_err = e
                try:
                    if os.path.exists(dest):
                        os.remove(dest)
                except Exception:
                    pass
        if not out:
            raise Exception(f"Download failed: {last_err}")

        self.set_progress(100)
        self.set_status(f"{kind.capitalize()} saved ✓")
        self.log(f"Saved : {out}")
        if show_dialog:
            size = self._fmt_size(os.path.getsize(out))
            label = "Original" + (f" ({size})" if size else "")
            Clock.schedule_once(
                lambda dt: self._show_done_dialog(kind if kind in ("image", "audio", "video") else "file",
                                                  label, path), 0.3)
            Clock.schedule_once(lambda dt: setattr(self.root.ids.pct_label, "text", ""), 0.4)

    def _queue_others_one(self, url, path, mode, quality):
        """Queue: fetch + download one OTHERS link with the routines above."""
        url  = self._capture_url(url)
        info = self._fetch_other_info(url)
        self.info = info
        self.log(f"Title    : {info.get('title') or '(untitled)'}")
        if info.get("_is_direct"):
            self._mode_override    = "direct"
            self._quality_override = "Original"
            self._download_direct(path, info, show_dialog=False)
            return
        eff     = "audio" if mode == "audio" else "video"
        heights = self._heights_from_info(info)
        self.available_heights = heights
        self._mode_override    = eff
        self._quality_override = self._queue_quality(eff, quality, heights)
        if eff == "audio":
            self._download_audio(path, info, show_dialog=False)
        else:
            self._download_other_video(path, info, show_dialog=False)

    # ─── Link / platform check ────────────────────────────────
    @staticmethod
    def _detect_platform(url):
        """Return the tab key a link belongs to ('youtube', 'facebook' ...) or None."""
        u = url.strip()
        if "://" not in u:
            u = "https://" + u
        host = (urlparse(u).hostname or "").lower()
        if re.search(r'(^|\.)pinterest\.', host):
            return "pinterest"
        for key, domains in PLATFORM_DOMAINS.items():
            if any(host == d or host.endswith("." + d) for d in domains):
                return key
        return None

    def _check_link(self, url):
        """True if the link belongs to the selected tab, otherwise show an error."""
        if self.platform_key == "capture":          # CAPTURE accepts a link from any site
            u    = url.strip()
            host = (urlparse(u if "://" in u else "https://" + u).hostname or "")
            if "." in host and " " not in u:
                return True
            self.set_status("Error: paste a valid video link")
            return False
        if self.platform_key == "others":           # OTHERS: any site that has no tab of its own
            u = url.strip()
            host = (urlparse(u if "://" in u else "https://" + u).hostname or "")
            actual = self._detect_platform(u)
            if actual:
                name = PLATFORM_NAMES[actual]
                self.set_status(f"Error: this is a {name} link - paste it in the {name.upper()} tab")
                self.root.ids.url.text = ""
                return False
            if "." in host and " " not in u:
                return True
            self.set_status("Error: paste a valid link")
            return False
        actual = self._detect_platform(url)
        if actual == self.platform_key:
            return True
        if actual:
            name = PLATFORM_NAMES[actual]
            self.set_status(f"Error: this is a {name} link - paste it in the {name.upper()} tab")
            self.root.ids.url.text = ""      # wrong tab -> erase the pasted link
        else:
            self.set_status(f"Error: not a valid {PLATFORM_NAMES[self.platform_key]} link")
        return False

    # ─── Get Info ─────────────────────────────────────────────
    def get_info(self):
        if self._queue_running:
            self.set_status("Queue is running - wait for it to finish or press Stop Queue")
            return
        url = self.root.ids.url.text.strip()
        if not url:
            self.set_status("Please enter a URL first")
            return
        if not self._check_link(url):
            return
        if self.platform_key in ("capture", "others"):
            url = self._capture_url(url)
        self.set_status("Fetching info…")
        self._clear_thumb()                     # forget the previous link's thumbnail
        # YouTube: the thumbnail address is known from the video id, so start loading it
        # right now (in parallel with the slower yt-dlp info request)
        self._thumb_early = self._thumb_early_failed = False
        if self.platform_key == "youtube" and not self._is_playlist_url(url):
            vid = self._extract_video_id(url)
            if vid:
                self._thumb_early = True
                self._start_thumb([f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg",
                                   f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"], early=True)

        def _highlight(dt):
            btn = self.root.ids.get_info_btn
            btn.md_bg_color = get_color_from_hex("#C2C0B6")
            btn.text_color  = get_color_from_hex("#262624")
        Clock.schedule_once(_highlight)

        threading.Thread(target=self._fetch_info, args=(url,), daemon=True).start()

    def _fetch_info(self, url):
        try:
            if self._is_playlist_url(url) and self.platform_key not in ("capture", "others"):
                self.is_playlist   = True
                self.available_heights = None
                pl = self._extract_info(
                    url, download=False,
                    extra_opts={"extract_flat": "in_playlist", "noplaylist": False}
                )
                self.playlist_info = pl
                self.info           = None
                Clock.schedule_once(lambda dt: self._set_items_mode(True))
                self._maybe_show_thumbnail(pl)
                entries = [e for e in (pl.get("entries") or []) if e]
                count   = len(entries)

                path         = self._get_path()
                playlist_dir = self._resolve_playlist_dir(path, pl.get("title") or "Playlist")
                downloaded     = self._load_history(playlist_dir)
                downloaded_ids = set(downloaded.keys())
                urls    = [self._video_url_for(e) for e in entries]
                vids    = [self._extract_video_id(e) or self._extract_video_id(u) for e, u in zip(entries, urls)]
                already = sum(1 for vid in vids if vid in downloaded_ids)
                new_count = count - already

                self.log(f"Playlist : {pl.get('title', 'Untitled')}")
                self.log(f"Total Playlist Songs : {count}")
                self.log(f"Already Downloaded   : {already}")
                self.log(f"New                  : {new_count}")
                self.log("Tip      : type PLAYLIST ITEMS (e.g. 11-20 or last 10) to download only some of them")
                self.set_status(f"Playlist ready — {new_count} new / {count} total")
                def _lbl(dt):
                    ids = self.root.ids
                    lbl = "Download Playlist" if self.download_mode == "video" else "Download Playlist Audio"
                    ids.download_btn.text = lbl
                Clock.schedule_once(_lbl)
            else:
                self.is_playlist    = False
                self.playlist_info  = None
                Clock.schedule_once(lambda dt: self._set_items_mode(False))
                is_pin   = self._is_pinterest_url(url) and self.platform_key != "capture"
                is_other = (self.platform_key == "others")
                self.image_options = None
                if is_pin:
                    info = self._fetch_pinterest_info(url)
                elif is_other:
                    info = self._info_cache.get(url)          # same link again -> instant
                    if info is None:
                        info = self._fetch_other_info(url)
                        if len(self._info_cache) >= 20:
                            self._info_cache.pop(next(iter(self._info_cache)))
                        self._info_cache[url] = info
                else:
                    info = self._info_cache.get(url)          # same link again -> instant
                    if info is None:
                        info = self._extract_info(url, download=False, extra_opts=self._FAST_INFO_OPTS)
                        if len(self._info_cache) >= 20:
                            self._info_cache.pop(next(iter(self._info_cache)))
                        self._info_cache[url] = info
                self.info = info
                self._maybe_show_thumbnail(info)

                if info.get("_is_direct"):                      # OTHERS: plain image / audio / video / file
                    self.available_heights = None
                    self.log(f"Title    : {info.get('title') or '(untitled)'}")
                    self.log(f"Type     : {self._DIRECT_LABELS.get(info['_direct_kind'], 'File')}")
                    if info.get("_direct_size"):
                        self.log(f"Size     : {self._fmt_size(info['_direct_size'])}")
                    self.log("Quality  : Original (saved exactly as it is)")
                    self.select_mode("direct")
                    self.set_status(f"Ready to download {info['_direct_kind']}")
                    return
                if is_other and self.download_mode == "direct":   # previous link was a plain file
                    self.select_mode("video")

                if info.get("_is_image"):
                    self.available_heights = None
                    self.log(f"Title    : {info.get('title') or '(untitled pin)'}")
                    self.log("Type     : Image post")
                    self.set_status("Checking available image sizes…")
                    self.image_options = self._probe_image_options(info)
                    self.log(f"Available: {', '.join(o[0] for o in self.image_options)}")
                    if self.download_mode != "image":
                        self.log("This pin is an image - switched to Image mode")
                    self.select_mode("image")
                    best_label = self.image_options[0][0]
                    def _img_q(dt):
                        self.root.ids.quality_btn.text = best_label
                    Clock.schedule_once(_img_q, 0.1)
                    self.set_status("Ready to download image")
                    return

                if is_pin and self.download_mode == "image":
                    self.log("This pin is a video - switched to Video mode")
                    self.select_mode("video")

                dur = int(info.get("duration") or 0)
                mins, secs = divmod(dur, 60)
                self.log(f"Title    : {info.get('title', '')}")
                self.log(f"Author   : {info.get('uploader') or ''}")
                self.log(f"Duration : {mins}m {secs:02d}s")

                heights = self._heights_from_info(info)
                self.available_heights = heights
                if heights:
                    self.log(f"Available: Best, {', '.join(f'{h}p' for h in reversed(heights))}")
                else:
                    self.log("Available: Best (exact resolutions could not be detected)")

                def _reset_quality(dt):
                    if self.download_mode in ("video", "capture"):
                        btn = self.root.ids.quality_btn
                        btn.text        = "Best"
                        btn.md_bg_color = get_color_from_hex("#3D3D3A")
                        btn.text_color  = get_color_from_hex("#C2C0B6")
                        self.root.ids.download_btn.text = self._download_label()
                Clock.schedule_once(_reset_quality)
                if self.platform_key == "capture":
                    self.set_status("Ready - enter timestamps and press Capture Frames")
                else:
                    self.set_status("Ready to download")
        except Exception as e:
            self.set_status(f"Error: {e}")
        finally:
            def _reset(dt):
                btn = self.root.ids.get_info_btn
                btn.md_bg_color = get_color_from_hex("#3D3D3A")
                btn.text_color  = get_color_from_hex("#C2C0B6")
            Clock.schedule_once(_reset)

    # ─── Thumbnail viewer (top of the Activity Log) ───────────
    def _pick_thumb_url(self, info):
        """Best thumbnail URL from a video / playlist / pin info dict (or None)."""
        if not isinstance(info, dict):
            return None
        if info.get("thumbnail"):
            return info["thumbnail"]
        for t in reversed(info.get("thumbnails") or []):      # last = best quality
            if isinstance(t, dict) and t.get("url"):
                return t["url"]
        for e in (info.get("entries") or []):                 # playlist: first song's thumbnail
            if e:
                u = self._pick_thumb_url(e)
                if u:
                    return u
        return None

    # yt-dlp skips a few slow, unneeded network requests for Get Info (downloads are not affected)
    _FAST_INFO_OPTS = {"extractor_args": {"youtube": {"skip": ["hls", "dash", "translated_subs"]}}}

    def _show_thumbnail(self, info):
        """Download the thumbnail of this info dict in the background and show it."""
        url = self._pick_thumb_url(info)
        if url:
            self._start_thumb([url])

    def _maybe_show_thumbnail(self, info):
        # skip if the quick YouTube thumbnail is already on its way (or loaded)
        if (not self._thumb_early) or self._thumb_early_failed:
            self._show_thumbnail(info)

    def _start_thumb(self, urls, early=False):
        self._thumb_token += 1
        threading.Thread(target=self._thumb_worker, args=(urls, self._thumb_token, early),
                         daemon=True).start()

    def _thumb_worker(self, urls, token, early=False):
        data, last_err = None, None
        for url in urls:                           # first address that works wins
            try:
                req = urllib.request.Request(url, headers={"User-Agent": self._BROWSER_UA})
                with urllib.request.urlopen(req, timeout=10) as r:
                    data = r.read(8_000_000)
                if data:
                    break
            except Exception as e:
                last_err = e
        if not data:
            if early:
                self._thumb_early_failed = True    # Get Info will load the thumbnail from the info instead
            else:
                self.log(f"  ⚠ Thumbnail preview failed: {last_err}")
            return
        try:
            base = os.path.join(tempfile.gettempdir(), f"uvd_thumb_{os.getpid()}_{token}")
            if data[:2] == b"\xff\xd8":              # already a JPEG -> save as is (fastest)
                dest = base + ".jpg"
                with open(dest, "wb") as f:
                    f.write(data)
            else:
                try:                               # convert (e.g. webp -> jpg) so Kivy can always show it
                    from PIL import Image as PILImage
                    from io import BytesIO
                    dest = base + ".jpg"
                    PILImage.open(BytesIO(data)).convert("RGB").save(dest, "JPEG", quality=92)
                except Exception:                  # no Pillow -> use the raw file
                    ext = os.path.splitext(urls[0].split("?")[0])[1].lower()
                    dest = base + (ext if ext in (".jpg", ".jpeg", ".png") else ".jpg")
                    with open(dest, "wb") as f:
                        f.write(data)
            Clock.schedule_once(lambda dt: self._apply_thumb(dest, token))
        except Exception as e:
            self.log(f"  ⚠ Thumbnail preview failed: {e}")

    def _apply_thumb(self, path, token):
        if token != self._thumb_token:             # a newer request / reset happened meanwhile
            try:
                os.remove(path)
            except Exception:
                pass
            return
        old = self.thumb_source
        self.thumb_source = path
        if old and old != path:
            try:
                os.remove(old)
            except Exception:
                pass

    def _clear_thumb(self):
        """Hide the thumbnail + dashed line (safe to call from any thread)."""
        self._thumb_token += 1                     # cancels a thumbnail that is still downloading
        def _do(dt):
            old = self.thumb_source
            self.thumb_source = ""
            if old:
                try:
                    os.remove(old)
                except Exception:
                    pass
        Clock.schedule_once(_do)

    # ─── Start Download ───────────────────────────────────────
    def start_download(self):
        if self.platform_key == "capture":
            self.start_capture()
            return
        if self._queue_running:                 # button reads "Stop Queue" while running
            self.stop_queue()
            return
        if not self.info and not self.playlist_info:
            if self._queue_waiting():           # nothing fetched -> download the queue
                self.start_queue()
                return
            self.set_status("Press 'Get Info' first")
            return
        if not self._check_link(self.root.ids.url.text.strip()):
            return
        threading.Thread(target=self.download, daemon=True).start()

    def download(self):
        path = self._get_path()
        try:
            os.makedirs(path, exist_ok=True)
        except Exception as e:
            self.set_status(f"Invalid path: {e}")
            return
        try:
            if self.is_playlist:
                self._download_playlist(path)
            elif self.info and self.info.get("_is_direct"):
                self._download_direct(path, self.info)
            elif self.info and self.info.get("_is_other") and self._mode() != "audio":
                self._download_other_video(path, self.info)
            elif self.info and self.info.get("_is_image"):
                self._download_pinterest_image(path, self.info)
            elif self.info and self.info.get("_is_pinterest"):
                self._download_pinterest_video(path, self.info)
            elif self._mode() == "audio":
                self._download_audio(path, self.info)
            else:
                self._download_video(path, self.info)
        except Exception as e:
            self.set_status(f"Error: {e}")

    # ─── Metadata Helper ──────────────────────────────────────
    def _get_metadata(self, info, track_number=None, total_tracks=None, playlist_title=None):
        """
        Build a dict of all available metadata from a yt-dlp info dict.
        Returns a flat dict with keys matching FFmpeg -metadata flags.
        """
        meta = {}

        if info.get("title"):
            meta["title"] = info["title"]

        uploader = info.get("uploader") or info.get("channel")
        if uploader:
            meta["artist"]       = uploader
            meta["album_artist"] = uploader

        if playlist_title:
            meta["album"] = playlist_title
        elif uploader:
            meta["album"] = uploader

        upload_date = info.get("upload_date")  # 'YYYYMMDD'
        if upload_date and len(upload_date) >= 4:
            meta["date"] = upload_date
            meta["year"] = upload_date[:4]

        if track_number is not None:
            if total_tracks:
                meta["track"] = f"{track_number}/{total_tracks}"
            else:
                meta["track"] = str(track_number)

        description = info.get("description")
        if description:
            meta["comment"] = description[:500]

        vid_id = info.get("id")
        if vid_id:
            meta["purl"] = f"https://www.youtube.com/watch?v={vid_id}"

        return meta

    def _metadata_to_ffmpeg_args(self, meta):
        """Convert metadata dict to a flat list of FFmpeg -metadata key=value args."""
        args = []
        for k, v in meta.items():
            args += ["-metadata", f"{k}={v}"]
        return args

    # ─── Thumbnail Helper ─────────────────────────────────────
    def _download_thumbnail(self, info, path, title):
        if not self.prefs.get("embed_thumbnail", True):
            return None
        thumb_url  = info.get("thumbnail")
        thumb_path = os.path.join(path, f"{title}_thumb.jpg")
        if not thumb_url:
            self.log("  ⚠ No thumbnail URL found")
            return None
        try:
            urllib.request.urlretrieve(thumb_url, thumb_path)
            self.log("Thumbnail downloaded ✓")
            return thumb_path
        except Exception as e:
            self.log(f"  ⚠ Thumbnail download failed: {e}")
            return None

    # ─── Fix Thumbnail (remove black bars) ───────────────────
    def _fix_thumbnail(self, thumb_path):
        try:
            from PIL import Image
        except ImportError:
            self.log("  ⚠ Pillow not installed — thumbnail embedded as-is")
            return

        try:
            img = Image.open(thumb_path).convert('RGB')
            w, h = img.size
            THRESHOLD = 25
            STEP      = max(1, w // 40)

            def row_is_black(y):
                return all(
                    img.getpixel((x, y))[c] <= THRESHOLD
                    for x in range(0, w, STEP)
                    for c in range(3)
                )

            top = 0
            for y in range(h):
                if not row_is_black(y):
                    top = y
                    break

            bottom = h
            for y in range(h - 1, -1, -1):
                if not row_is_black(y):
                    bottom = y + 1
                    break

            if top > 0 or bottom < h:
                img = img.crop((0, top, w, bottom))
                self.log(f"  Black bars removed (top {top}px / bottom {h - bottom}px)")
            else:
                self.log("  No black bars detected")

            img.save(thumb_path, 'JPEG', quality=95)
            self.log("Thumbnail saved ✓")

        except Exception as e:
            self.log(f"  ⚠ Thumbnail fix failed: {e}")

    # ─── History Helpers ──────────────────────────────────────
    def _history_path(self, playlist_dir):
        return os.path.join(playlist_dir, ".download_history.json")

    def _load_history(self, playlist_dir):
        """Returns a dict of {video_id: title} for everything already downloaded.
        Normalizes older history formats (a plain list of URLs, or the old
        {title: url} format — which could lose entries whenever two songs
        shared the same title) into the id-keyed format, so an existing
        history file keeps working correctly after this fix."""
        path = self._history_path(playlist_dir)
        if not os.path.exists(path):
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, IOError):
            return {}

        normalized = {}

        if isinstance(data, list):
            # very old format: plain list of URLs
            for url in data:
                vid = self._extract_video_id(url)
                if vid:
                    normalized[vid] = url

        elif isinstance(data, dict):
            for key, value in data.items():
                vid = self._extract_video_id(key)
                if vid:
                    # already id-keyed (new format): value is the title
                    normalized[vid] = value
                    continue
                # old format: key was the title, value was the url
                vid = self._extract_video_id(value)
                if vid:
                    normalized[vid] = key

        return normalized

    def _save_history(self, playlist_dir, downloaded):
        path = self._history_path(playlist_dir)
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(downloaded, f, indent=2, ensure_ascii=False)
        except IOError as e:
            self.log(f"  ⚠ Could not save history: {e}")

    def _resolve_playlist_dir(self, path, playlist_title):
        """Resolve the folder this playlist's songs/history live (or will
        live) in, without nesting a duplicate same-named subfolder when
        `path` already points directly at a folder matching the playlist's
        name. Used by both Get Info (to preview already-downloaded vs new
        counts) and the actual download, so they always agree."""
        safe_title = re.sub(r'[^\w\s-]', '', playlist_title).strip()

        def _norm(s):
            return re.sub(r'[\W_]+', '', s).lower()

        last_component = os.path.basename(os.path.normpath(path))
        if _norm(last_component) == _norm(safe_title):
            return path
        return os.path.join(path, safe_title)

    # ─── Playlist Download ────────────────────────────────────
    def _download_playlist(self, path, show_dialog=True):
        entries = [e for e in (self.playlist_info.get("entries") or []) if e]
        urls    = [self._video_url_for(e) for e in entries]
        ids     = [self._extract_video_id(e) or self._extract_video_id(u) for e, u in zip(entries, urls)]
        total   = len(urls)

        playlist_title = self.playlist_info.get("title") or "Playlist"
        playlist_dir   = self._resolve_playlist_dir(path, playlist_title)
        os.makedirs(playlist_dir, exist_ok=True)

        downloaded     = self._load_history(playlist_dir)   # {video_id: title}
        downloaded_ids = set(downloaded.keys())

        spec     = self._items_text().strip()
        selected = self._parse_items(spec, total)            # ValueError -> shown as an error
        chosen   = set(selected)
        if spec:
            self.log(f"Playlist items : {spec}  ->  {len(selected)} of {total} video(s)")
        new_urls = [u for i, (u, vid) in enumerate(zip(urls, ids), start=1)
                    if i in chosen and vid not in downloaded_ids]
        skipped  = len(selected) - len(new_urls)

        # Download in DESCENDING order: the newest video (last position in the
        # playlist) first, then going down to the oldest one.
        # Track numbers still use the original playlist position (see url_to_index).
        new_urls.reverse()

        if skipped > 0:
            self.log(f"Already downloaded : {skipped} song(s) — skipping")
        if not new_urls:
            self.set_status("Everything is up to date — nothing new to download ✓")
            self.log(f"All {len(selected)} selected song(s) already in: {playlist_dir}")
            if show_dialog:
                Clock.schedule_once(
                    lambda dt: self._show_done_dialog(
                        "playlist", f"0 new  |  {len(selected)} already downloaded", playlist_dir
                    ), 0.3
                )
            return

        self.log(f"New songs to download : {len(new_urls)} of {len(selected)}  (newest first)")

        self._pl_total = len(new_urls)
        failed = []

        # Build full URL→index map so track numbers reflect original playlist order
        url_to_index = {u: i + 1 for i, u in enumerate(urls)}

        for idx, video_url in enumerate(new_urls, start=1):
            if self._queue_stop:
                raise QueueStopped("Stopped by user")
            self._pl_idx = idx
            self.set_status(f"Song {idx} of {len(new_urls)}…")
            self.set_progress((idx - 1) / len(new_urls) * 100)
            try:
                info = self._extract_info(video_url, download=False)
                self.log(f"[{idx}/{len(new_urls)}] {info.get('title', '')}")

                track_num = url_to_index.get(video_url, idx)

                if self._mode() == "audio":
                    self._download_audio(
                        playlist_dir, info,
                        show_dialog=False,
                        track_number=track_num,
                        total_tracks=total,
                        playlist_title=playlist_title
                    )
                else:
                    self._download_video(
                        playlist_dir, info,
                        show_dialog=False,
                        track_number=track_num,
                        total_tracks=total,
                        playlist_title=playlist_title
                    )

                self.set_progress(idx / len(new_urls) * 100)

                vid = self._extract_video_id(info) or self._extract_video_id(video_url)
                if vid:
                    downloaded[vid] = info.get("title", video_url)
                    self._save_history(playlist_dir, downloaded)

            except QueueStopped:
                raise
            except Exception as e:
                self.log(f"  ✗ Skipped (will retry next time): {e}")
                failed.append(video_url)

        self._pl_total = 0
        self._pl_idx   = 0

        self.set_progress(100)
        done = len(new_urls) - len(failed)
        self.set_status(f"Done — {done} new song(s) downloaded ✓")
        self.log(f"Saved to : {playlist_dir}")
        if failed:
            self.log(f"Failed (will retry next time) : {len(failed)} song(s)")

        summary = f"{done} new  |  {skipped} already had  |  {total} total"
        if show_dialog:
            Clock.schedule_once(
                lambda dt: self._show_done_dialog("playlist", summary, playlist_dir), 0.3
            )

    # ─── Audio Download ───────────────────────────────────────
    def _download_audio(self, path, info, show_dialog=True,
                        track_number=None, total_tracks=None, playlist_title=None):
        fmt = self._quality_text()
        if fmt not in AUDIO_FORMATS:      # nothing / wrong value selected -> MP3 by default
            fmt = "MP3"

        video_url = self._video_url_for(info)
        title     = re.sub(r'[^\w\s-]', '', info.get("title", "audio"))

        self.set_status("Downloading audio…")
        self.set_progress(0)

        raw_template = os.path.join(path, f"a_{title}.%(ext)s")
        time_range = None if track_number is not None else self._parse_range(self._range_text())
        raw = self._ytdlp_download(video_url, "bestaudio/best", raw_template, time_range)
        self.log(f"Audio source downloaded ✓")

        ext    = fmt.lower()
        output = os.path.join(path, f"{title}.{ext}")

        # Collect metadata
        meta      = self._get_metadata(info, track_number, total_tracks, playlist_title)
        meta_args = self._metadata_to_ffmpeg_args(meta)
        self.log(f"Metadata : title={meta.get('title','')} | artist={meta.get('artist','')} | year={meta.get('date','')}")

        # Download & fix thumbnail
        thumb_path = self._download_thumbnail(info, path, title)
        if thumb_path:
            self._fix_thumbnail(thumb_path)

        if self.ffmpeg:
            if ext == "mp3":
                if thumb_path and os.path.exists(thumb_path):
                    self.set_status("Embedding thumbnail + metadata…")
                    cmd = [
                        self.ffmpeg,
                        '-i', raw,
                        '-i', thumb_path,
                        '-map', '0:a',
                        '-map', '1:v',
                        '-c:a', 'libmp3lame',
                        '-ab', '192k',
                        '-c:v', 'mjpeg',
                        '-id3v2_version', '3',
                        '-metadata:s:v', 'title=Album cover',
                        '-metadata:s:v', 'comment=Cover (front)',
                    ] + meta_args + ['-y', output]
                else:
                    self.set_status("Embedding metadata…")
                    cmd = [
                        self.ffmpeg,
                        '-i', raw,
                        '-acodec', 'libmp3lame',
                        '-ab', '192k',
                    ] + meta_args + ['-y', output]
            else:
                # WAV — embed metadata (limited tag support but still useful)
                self.set_status("Embedding metadata…")
                cmd = [
                    self.ffmpeg,
                    '-i', raw,
                    '-acodec', 'pcm_s16le',
                ] + meta_args + ['-y', output]

            subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
            if os.path.exists(raw):
                os.remove(raw)

            if thumb_path and os.path.exists(thumb_path):
                os.remove(thumb_path)

            self.set_status(f"Audio saved as {fmt} ✓")
            self.log(f"Saved : {output}")

        else:
            self.set_status("Saved raw (install FFmpeg to convert + embed metadata)")
            self.log(f"Saved : {raw}")
            if thumb_path and os.path.exists(thumb_path):
                os.remove(thumb_path)

        self.set_progress(100)
        if show_dialog:
            Clock.schedule_once(lambda dt: self._show_done_dialog("audio", fmt, path), 0.3)
            Clock.schedule_once(lambda dt: setattr(self.root.ids.pct_label, "text", ""), 0.4)

    # ─── Video Download ───────────────────────────────────────
    def _download_video(self, path, info, show_dialog=True,
                        track_number=None, total_tracks=None, playlist_title=None):
        quality = self._quality_text()
        if quality in ("Choose Quality", "Choose Quality  ›", ""):
            raise Exception("Select a quality from the dropdown first")

        if quality == "Best":
            height = None
        else:
            try:
                height = int(quality.replace('p', ''))
            except ValueError:
                raise Exception(f"Invalid quality selection: {quality}")

        video_url = self._video_url_for(info)
        title     = re.sub(r'[^\w\s-]', '', info.get("title", "video"))
        time_range = None if track_number is not None else self._parse_range(self._range_text())

        self.set_status(f"Fetching {quality} stream…")
        if height is None:
            heights   = self._heights_from_info(info)
            res_label = f"{max(heights)}p" if heights else "best"
            video_selector = "bestvideo/best"
        else:
            res_label = quality
            # bestvideo = separate video stream (YouTube etc.); best[...] = combined
            # video+audio stream (Facebook, Instagram, X ...)
            video_selector = (f"bestvideo[height={height}][ext=mp4]/bestvideo[height={height}]"
                              f"/best[height={height}]")
        video_template = os.path.join(path, f"v_{title}.%(ext)s")
        try:
            video_file = self._ytdlp_download(video_url, video_selector, video_template, time_range)
        except Exception:
            raise Exception(f"{quality} not available for this video")

        self.set_status("Downloading audio…")
        self.set_progress(0)
        audio_template = os.path.join(path, f"a_{title}.%(ext)s")
        audio_file = self._ytdlp_download(video_url, "bestaudio/best", audio_template, time_range)

        self.log(f"Video : {quality}" + (f" ({res_label})" if height is None else ""))

        # Collect metadata
        meta = self._get_metadata(info, track_number, total_tracks, playlist_title)
        self.log(f"Metadata : title={meta.get('title','')} | artist={meta.get('artist','')} | year={meta.get('date','')}")

        if self.ffmpeg:
            self._merge(
                video_file, audio_file, path,
                res_label, info,
                show_dialog, meta
            )
        else:
            self.set_status("Downloaded (install FFmpeg to merge + embed metadata)")
            if show_dialog:
                Clock.schedule_once(lambda dt: self._show_done_dialog("video", res_label, path), 0.3)

    # ─── Merge (with metadata) ────────────────────────────────
    def _merge(self, video, audio, path, res, info, show_dialog=True, meta=None):
        self.set_status("Merging streams + embedding metadata…")
        title  = re.sub(r'[^\w\s-]', '', info.get("title", "video"))
        output = os.path.join(path, f"{title}_{res}.mp4")

        meta_args = self._metadata_to_ffmpeg_args(meta) if meta else []

        # MP4 supports a rich set of metadata tags via the mov_text / mp4 container.
        # We also embed the thumbnail as a cover image inside the MP4.
        thumb_path = self._download_thumbnail(info, path, title)
        if thumb_path:
            self._fix_thumbnail(thumb_path)

        if thumb_path and os.path.exists(thumb_path):
            self.set_status("Merging + embedding thumbnail + metadata…")
            cmd = [
                self.ffmpeg,
                '-i', video,
                '-i', audio,
                '-i', thumb_path,
                '-map', '0:v',
                '-map', '1:a',
                '-map', '2:v',
                '-c:v:0', 'copy',
                '-c:a',   'copy',
                '-c:v:1', 'mjpeg',
                '-disposition:v:1', 'attached_pic',
            ] + meta_args + ['-y', output]
        else:
            cmd = [
                self.ffmpeg,
                '-i', video,
                '-i', audio,
                '-c', 'copy',
            ] + meta_args + ['-y', output]

        result = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)

        # Clean up temp files
        if os.path.exists(video):
            os.remove(video)
        if os.path.exists(audio):
            os.remove(audio)
        if thumb_path and os.path.exists(thumb_path):
            os.remove(thumb_path)

        if result.returncode != 0:
            raise Exception("FFmpeg merge failed")

        self.set_status("Download complete ✓")
        self.log(f"Saved : {output}")
        self.set_progress(100)
        if show_dialog:
            Clock.schedule_once(lambda dt: self._show_done_dialog("video", res, path), 0.3)
            Clock.schedule_once(lambda dt: setattr(self.root.ids.pct_label, "text", ""), 0.4)

    # ─── Pinterest downloads ──────────────────────────────────
    def _download_pinterest_video(self, path, info, show_dialog=True):
        quality = self._quality_text()
        try:
            height = int(quality.replace('p', ''))
        except ValueError:
            height = None
            quality = "Best"

        video_url  = self._video_url_for(info)
        title      = self._pin_title(info)
        time_range = self._parse_range(self._range_text())
        if height:
            selector = (f"bestvideo*[height<={height}]+bestaudio/"
                        f"best[height<={height}]/best")
        else:
            selector = "bestvideo*+bestaudio/best"

        self.set_status("Downloading Pinterest video…")
        self.set_progress(0)
        template = os.path.join(path, f"{title}.%(ext)s")
        out = self._ytdlp_download(video_url, selector, template, time_range,
                                   extra_opts={"merge_output_format": "mp4"})

        self.set_progress(100)
        self.set_status("Download complete ✓")
        self.log(f"Saved : {out}")
        if show_dialog:
            Clock.schedule_once(lambda dt: self._show_done_dialog("video", quality, path), 0.3)
            Clock.schedule_once(lambda dt: setattr(self.root.ids.pct_label, "text", ""), 0.4)

    def _http_download(self, url, dest, referer=None):
        headers = {"User-Agent": self._BROWSER_UA}
        if referer:
            headers["Referer"] = referer
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done  = 0
            while True:
                chunk = r.read(64 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if total:
                    self.set_progress(done / total * 100)

    def _download_pinterest_image(self, path, info, show_dialog=True):
        self.set_status("Downloading image…")
        self.set_progress(0)
        title    = self._pin_title(info)
        out      = None
        last_err = None
        # size picked in the quality dropdown (falls back to the best one)
        quality = self._quality_text()
        options = self.image_options or []
        chosen  = next((o for o in options if o[0] == quality), options[0] if options else None)
        suffix  = ""
        urls    = []
        if chosen:
            urls.append(chosen[1])
            if chosen[2] != "originals":
                suffix = "_" + chosen[2]
        urls += [u for u in (info.get("_image_urls") or []) if u not in urls]
        for img_url in urls:
            ext  = os.path.splitext(img_url.split("?")[0])[1] or ".jpg"
            dest = os.path.join(path, f"{title}{suffix}{ext}")
            try:
                self._http_download(img_url, dest)
                out = dest
                break
            except Exception as e:
                last_err = e
        if not out:
            raise Exception(f"Image download failed: {last_err}")

        self.set_progress(100)
        self.set_status("Image saved ✓")
        self.log(f"Saved : {out}")
        if show_dialog:
            Clock.schedule_once(lambda dt: self._show_done_dialog("image", chosen[0] if chosen else "Original", path), 0.3)
            Clock.schedule_once(lambda dt: setattr(self.root.ids.pct_label, "text", ""), 0.4)

    # ═════════════════════════════════════════════════════════
    #  CAPTURE  -  exact frame(s) of a video at the given timestamps
    # ═════════════════════════════════════════════════════════
    _DIRECT_PROTOCOLS = ("https", "http", "m3u8", "m3u8_native")

    @staticmethod
    def _capture_url(url):
        url = (url or "").strip()
        return url if "://" in url else "https://" + url

    @staticmethod
    def _fmt_stamp(sec, sep="-"):
        # seconds -> 00-01-20 (file names) or 00:01:20 (log); milliseconds only when present
        ms = int(round(sec * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        out = sep.join(f"{v:02d}" for v in (h, m, s))
        return out + (("-" if sep == "-" else ".") + f"{ms:03d}" if ms else "")

    @staticmethod
    def _unique_path(p):
        if not os.path.exists(p):
            return p
        base, ext = os.path.splitext(p)
        n = 2
        while os.path.exists(f"{base} ({n}){ext}"):
            n += 1
        return f"{base} ({n}){ext}"

    def _parse_timestamps(self, text):
        # '01:20, 2:03:10.5, 95' -> [('01:20', 80.0), ('2:03:10.5', 7390.5), ('95', 95.0)]
        text = (text or "").strip()
        if not text:
            raise Exception("Enter at least one timestamp, e.g. 01:20, 02:45")
        result, seen = [], set()
        for part in re.split(r'\s*[,;]\s*', text):
            part = part.strip()
            if not part:
                continue
            if not re.fullmatch(r'\d+(?::\d{1,2}){0,2}(?:\.\d+)?', part):
                raise Exception(f"Invalid timestamp '{part}'. Use 01:20 or 1:02:10, separated by commas")
            sec = 0.0
            for n in part.split(":"):
                sec = sec * 60 + float(n)
            if sec not in seen:
                seen.add(sec)
                result.append((part, sec))
        if not result:
            raise Exception("Enter at least one timestamp, e.g. 01:20, 02:45")
        return result

    def _pick_capture_source(self, info, height):
        # the video stream to read frames from: highest resolution <= chosen one
        # (direct http/HLS streams are preferred because ffmpeg can seek in them)
        fmts = [f for f in (info.get("formats") or [])
                if f.get("url") and f.get("vcodec") != "none"
                and f.get("ext") != "mhtml" and f.get("height")]
        if not fmts:
            if info.get("url"):
                return {"url": info["url"], "http_headers": info.get("http_headers") or {},
                        "height": info.get("height")}
            return None
        pool = [f for f in fmts if int(f["height"]) <= height] if height else fmts
        pool = pool or fmts
        if not height:                       # "Best": stay at 1080p or lower - 4K/8K streams are very slow to decode
            pool = [f for f in pool if int(f["height"]) <= 1080] or pool
        def _rank(f):
            vc = (f.get("vcodec") or "").lower()
            return (int(f["height"]),
                    f.get("protocol") in self._DIRECT_PROTOCOLS,
                    vc.startswith(("avc", "h264")),
                    f.get("ext") == "mp4",
                    f.get("tbr") or 0)
        best = max(pool, key=_rank)
        if best.get("protocol") not in self._DIRECT_PROTOCOLS:
            return None                      # fragmented stream -> use the short-download method
        if not best.get("http_headers"):
            best = dict(best, http_headers=info.get("http_headers") or {})
        return best

    def _ffmpeg_frame(self, src, headers, sec, out, ext, timeout=120):
        # -ss BEFORE -i = fast seek, and ffmpeg still decodes up to the exact time
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
        if headers and str(src).startswith("http"):
            cmd += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
        cmd += ["-ss", f"{max(sec, 0):.3f}", "-i", src, "-frames:v", "1", "-an", "-sn"]
        if ext == "jpg":
            cmd += ["-q:v", "2"]             # high quality JPEG
        cmd += [out]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=timeout,
                               stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        except Exception:
            return False
        ok = r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 0
        if not ok and os.path.exists(out):
            try:
                os.remove(out)
            except Exception:
                pass
        return ok

    def _frame_via_section(self, page_url, sec, height, out, ext):
        # fallback: download only ~6 seconds around the timestamp, then take the frame from that clip
        start = max(0.0, sec - 2.0)
        tmp   = tempfile.mkdtemp(prefix="uvd_cap_")
        try:
            if height:
                sel = f"bestvideo[height<={height}]/best[height<={height}]/best"
            else:
                sel = "bestvideo/best"
            clip = self._ytdlp_download(page_url, sel, os.path.join(tmp, "seg.%(ext)s"),
                                        (start, sec + 2.0))
            return self._ffmpeg_frame(clip, None, sec - start, out, ext)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def start_capture(self):
        ids = self.root.ids
        if self._capturing:
            self.set_status("A capture is already running")
            return
        if self._queue_running:
            self.set_status("Queue is running - wait for it to finish or press Stop Queue")
            return
        url = ids.url.text.strip()
        if not url:
            self.set_status("Please enter a URL first")
            return
        if not self._check_link(url):
            return
        try:
            stamps = self._parse_timestamps(ids.time_range.text)
        except Exception as e:
            self.set_status(f"Error: {e}")
            return
        if not self.ffmpeg:
            self.set_status("Error: FFmpeg is required for CAPTURE")
            return
        self._capturing = True
        threading.Thread(
            target=self._capture_worker,
            args=(self._capture_url(url), stamps, self.capture_format,
                  self._quality_text(), self._get_path()),
            daemon=True).start()

    def _capture_worker(self, url, stamps, ext, quality, path):
        saved, failed = [], []
        try:
            os.makedirs(path, exist_ok=True)
            m      = re.fullmatch(r'(\d+)p', quality or "")
            height = int(m.group(1)) if m else None
            self.set_progress(0)
            self.set_status("Reading video info…")

            info = self._info_cache.get(url)
            if info is None:
                info = self._extract_info(url, download=False, extra_opts=self._FAST_INFO_OPTS)
                if len(self._info_cache) >= 20:
                    self._info_cache.pop(next(iter(self._info_cache)))
                self._info_cache[url] = info
            if info.get("entries"):                       # a playlist link -> use its first video
                first = next((e for e in info["entries"] if e), None)
                if not first:
                    raise Exception("No video found in this link")
                info = first if first.get("formats") else self._extract_info(
                    self._video_url_for(first), download=False)

            page_url = info.get("webpage_url") or url
            title    = re.sub(r'[^\w\s-]', '', info.get("title") or "frame").strip()[:80] or "frame"
            duration = float(info.get("duration") or 0)
            src      = self._pick_capture_source(info, height)

            self.log(f"Title    : {info.get('title', '')}")
            self.log(f"Capture  : {len(stamps)} frame(s) as {ext.upper()}"
                     + (f"  |  source {src['height']}p" if src and src.get("height") else ""))

            total   = len(stamps)
            lock    = threading.Lock()
            counter = [0]

            def _one(i, label, sec):
                clock, out, ok = self._fmt_stamp(sec, ":"), None, False
                try:
                    if duration and sec > duration:
                        self.log(f"  ✗ {label} is after the end of the video "
                                 f"({self._fmt_stamp(duration, ':')}) - skipped")
                    else:
                        out = self._unique_path(os.path.join(
                            path, f"{title}_{self._fmt_stamp(sec, '-')}.{ext}"))
                        if src:
                            ok = self._ffmpeg_frame(src["url"], src.get("http_headers"),
                                                    sec, out, ext, timeout=45)
                        if not ok:
                            if src:
                                self.log(f"  direct seek failed at {clock} - trying a short download…")
                            ok = self._frame_via_section(page_url, sec, height, out, ext)
                        if ok:
                            self.log(f"[{i}/{total}] {clock}  ->  {os.path.basename(out)} ✓")
                        else:
                            self.log(f"  ✗ Could not capture {label}")
                except Exception as e:
                    ok = False
                    self.log(f"  ✗ {label}: {e}")
                with lock:
                    counter[0] += 1
                    self.set_progress(counter[0] / total * 100)
                return label, (out if ok else None)

            self.set_status(f"Capturing {total} frame(s)…")
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(4, total)) as workers:
                futures = [workers.submit(_one, i, l, s) for i, (l, s) in enumerate(stamps, start=1)]
                for fut in futures:
                    label, out = fut.result()
                    if out:
                        saved.append(out)
                    else:
                        failed.append(label)

            if saved:
                self.set_progress(100)
                self.set_status(f"Done - {len(saved)} frame(s) saved ✓")
                self.log(f"Saved to : {path}")
                summary = f"{len(saved)} frame(s)  |  {ext.upper()}"
                if failed:
                    summary += f"  |  {len(failed)} failed"
                Clock.schedule_once(lambda dt: self._show_done_dialog("capture", summary, path), 0.3)
            else:
                self.set_status("Error: no frame could be captured")
        except Exception as e:
            self.set_status(f"Error: {e}")
        finally:
            self._capturing = False
            Clock.schedule_once(lambda dt: setattr(self.root.ids.pct_label, "text", ""), 0.4)

    # ─── Preferences (Settings page) ──────────────────────────
    def _load_prefs(self):
        prefs = dict(DEFAULT_PREFS)
        try:
            with open(PREFS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                for k in DEFAULT_PREFS:
                    if k in data:
                        prefs[k] = data[k]
        except (IOError, ValueError):
            pass
        return prefs

    def _save_prefs(self):
        try:
            with open(PREFS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.prefs, f, indent=2)
        except IOError as e:
            self.log(f"  ⚠ Could not save settings: {e}")

    def _refresh_prefs_ui(self):
        ids = self.settings_page.ids
        for key, btn in (("sound", ids.sound_btn), ("embed_thumbnail", ids.thumb_btn),
                     ("queue_enabled", ids.queue_btn)):
            on = bool(self.prefs.get(key, True))
            btn.text        = "ON" if on else "OFF"
            btn.md_bg_color = get_color_from_hex("#C2C0B6" if on else "#3D3D3A")
            btn.text_color  = get_color_from_hex("#262624" if on else "#C2C0B6")
        ids.folder_lbl.text = self.prefs.get("default_folder") or default_downloads_dir()
        self._apply_queue_pref()

    def _apply_queue_pref(self):
        """Show / hide the Add To Queue button on the downloader tab."""
        from kivy.metrics import dp
        btn = self.root.ids.add_queue_btn
        on  = bool(self.prefs.get("queue_enabled", True)) and self.platform_key != "capture"
        btn.opacity  = 1 if on else 0
        btn.disabled = not on
        btn.width    = dp(150) * UI_SCALE if on else 0

    def toggle_pref(self, key):
        self.prefs[key] = not self.prefs.get(key, True)
        self._save_prefs()
        self._refresh_prefs_ui()

    def choose_default_folder(self):
        from tkinter import filedialog, Tk
        root = Tk(); root.withdraw()
        folder = filedialog.askdirectory()
        root.destroy()
        if folder:
            self.prefs["default_folder"] = folder
            self._save_prefs()
            self._refresh_prefs_ui()
            self._set_path(folder)

    # ─── Completion sound ─────────────────────────────────────
    def _make_chime(self):
        """Build a short 3-note chime WAV once (no external sound file needed)."""
        wav_path = os.path.join(tempfile.gettempdir(), "uvd_done_chime.wav")
        if os.path.exists(wav_path) and os.path.getsize(wav_path) > 0:
            return wav_path
        rate  = 44100
        notes = [(523.25, 0.16), (659.25, 0.16), (783.99, 0.55)]   # C5 E5 G5
        samples = array("h")
        for freq, dur in notes:
            n = int(rate * dur)
            for i in range(n):
                t   = i / rate
                env = min(1.0, i / (rate * 0.005)) * math.exp(-5.0 * t / dur)
                val = (math.sin(2 * math.pi * freq * t)
                       + 0.25 * math.sin(2 * math.pi * freq * 2 * t)) / 1.25
                samples.append(int(val * env * 0.6 * 32767))
        if sys.byteorder == "big":
            samples.byteswap()
        with wave.open(wav_path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(samples.tobytes())
        return wav_path

    def play_done_sound(self):
        # Windows: play the system's own notification sound (instant, same as a real popup)
        if sys.platform.startswith("win"):
            try:
                import winsound
                media = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Media")
                for name in ("Windows Notify System Generic.wav", "Windows Notify Messaging.wav"):
                    f = os.path.join(media, name)
                    if os.path.exists(f):
                        winsound.PlaySound(f, winsound.SND_FILENAME | winsound.SND_ASYNC)
                        return
                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
                return
            except Exception:
                pass
        # other systems: the built-in chime
        try:
            wav_path = self._make_chime()
        except Exception as e:
            self.log(f"  ⚠ Could not create sound: {e}")
            return
        try:
            from kivy.core.audio import SoundLoader
            snd = SoundLoader.load(wav_path)
            if snd:
                self._done_sound = snd      # keep a reference while it plays
                snd.play()
        except Exception:
            pass

    # ─── Open the download folder in the file manager ─────────
    def open_folder(self, path):
        try:
            if not os.path.isdir(path):
                self.set_status("Folder not found")
                return
            if sys.platform.startswith("win"):
                os.startfile(os.path.normpath(path))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:
            self.set_status(f"Could not open folder: {e}")

    # ─── Download Complete Dialog ─────────────────────────────
    def _show_done_dialog(self, media_type, quality, path):
        from kivymd.uix.dialog    import MDDialog
        from kivymd.uix.button    import MDFlatButton, MDRectangleFlatButton
        from kivymd.uix.boxlayout import MDBoxLayout
        from kivymd.uix.label     import MDLabel, MDIcon
        from kivy.metrics import dp

        type_labels = {"video": "VIDEO", "audio": "AUDIO", "playlist": "PLAYLIST", "image": "IMAGE", "queue": "QUEUE", "capture": "FRAMES", "file": "FILE"}
        label = type_labels.get(media_type, media_type.upper())

        content = MDBoxLayout(orientation="vertical", spacing=dp(10),
                              padding=[dp(4), dp(4), dp(4), dp(12)], adaptive_height=True)
        header  = MDBoxLayout(orientation="horizontal", adaptive_height=True,
                              spacing=dp(8), padding=[0, 0, 0, dp(6)])
        icon_lbl = MDIcon(icon="check-circle", theme_text_color="Custom",
                          text_color=get_color_from_hex("#C2C0B6"), font_size=dp(24))
        icon_lbl.size_hint = (None, None)
        icon_lbl.size = (dp(30), dp(30))
        title_lbl = MDLabel(text="Download Complete", font_style="H6", bold=True,
                            theme_text_color="Custom",
                            text_color=get_color_from_hex("#C2C0B6"), adaptive_height=True)
        header.add_widget(icon_lbl)
        header.add_widget(title_lbl)
        content.add_widget(header)

        def _row(caption, value):
            row = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
            row.add_widget(MDLabel(text=caption, font_style="Caption", bold=True,
                                   theme_text_color="Custom",
                                   text_color=get_color_from_hex("#6E6D66"), adaptive_height=True))
            row.add_widget(MDLabel(text=value, font_style="Body2",
                                   theme_text_color="Custom",
                                   text_color=get_color_from_hex("#C2C0B6"), adaptive_height=True))
            return row

        content.add_widget(_row("TYPE", label))
        content.add_widget(_row("QUALITY / FORMAT", quality))
        content.add_widget(_row("SAVED TO", path))

        def _close(inst): dialog.dismiss()
        def _open(inst):
            self.open_folder(path)
            dialog.dismiss()

        open_btn = MDRectangleFlatButton(text="Open In Folder",
                                         theme_text_color="Custom",
                                         text_color=get_color_from_hex("#C2C0B6"),
                                         line_color=get_color_from_hex("#C2C0B6"),
                                         size_hint=(0.29, None), height=dp(44))
        open_btn.bind(on_release=_open)
        ok_btn = MDFlatButton(text="OK", md_bg_color=get_color_from_hex("#C2C0B6"),
                              theme_text_color="Custom",
                              text_color=get_color_from_hex("#262624"),
                              size_hint=(0.29, None), height=dp(44))
        ok_btn.bind(on_release=_close)
        btn_row = MDBoxLayout(orientation="horizontal", adaptive_height=True,
                              spacing=dp(14), padding=[0, dp(10), 0, 0])
        btn_row.add_widget(MDBoxLayout(size_hint_x=0.42))
        btn_row.add_widget(open_btn)
        btn_row.add_widget(ok_btn)
        content.add_widget(btn_row)

        dialog = MDDialog(type="custom", content_cls=content, radius=[16, 16, 16, 16],
                          md_bg_color=get_color_from_hex("#30302E"), buttons=[])
        dialog.open()
        if self.prefs.get("sound", True):     # sound and popup appear together
            self.play_done_sound()

    # ─── Reset ────────────────────────────────────────────────
    def _animate_reset(self):
        """Reset button feedback: the tab lights up and its icon spins once."""
        from kivy.animation import Animation
        item = self.root.ids.nav_reset
        Animation.cancel_all(item)
        item.spin     = 0
        item.selected = True
        anim = Animation(spin=360, duration=0.6, t="out_cubic")
        anim.bind(on_complete=lambda *a: setattr(item, "selected", False))
        anim.start(item)

    def reset_all(self):
        if self._queue_running:
            self.set_status("Queue is running - press Stop Queue before resetting")
            return
        self._animate_reset()
        self.queue_items = []                   # Reset also empties the queue
        self._urls = {}
        self._ranges = {}
        self._ranges_pl = {}
        self.capture_format = "jpg"
        self.info          = None
        self.playlist_info = None
        self.is_playlist   = False
        self.available_heights = None
        self.image_options = None
        self._clear_thumb()                     # Reset also removes the thumbnail
        self._info_cache = {}
        if self._menu:
            self._menu.dismiss()
            self._menu = None

        def _update(dt):
            ids = self.root.ids
            self._set_items_mode(False)
            self._ranges_pl = {}
            ids.url.text                   = ""
            ids.time_range.text            = ""
            ids.btn_video.md_bg_color      = get_color_from_hex("#C2C0B6")
            ids.btn_video.text_color       = get_color_from_hex("#262624")
            ids.btn_audio.md_bg_color      = get_color_from_hex("#3D3D3A")
            ids.btn_audio.text_color       = get_color_from_hex("#C2C0B6")
            ids.quality_section_label.text = "CHOOSE QUALITY AND GET INFO"
            ids.quality_btn.text           = "Best"
            ids.quality_btn.md_bg_color    = get_color_from_hex("#3D3D3A")
            ids.quality_btn.text_color     = get_color_from_hex("#C2C0B6")
            ids.get_info_btn.md_bg_color   = get_color_from_hex("#3D3D3A")
            ids.get_info_btn.text_color    = get_color_from_hex("#C2C0B6")
            ids.download_btn.text          = "Download Video"
            self._set_path(self._valid_folder(self.prefs.get("last_folder") or self.prefs.get("default_folder")),
                           remember=False)
            ids.progress.value             = 0
            ids.pct_label.text             = ""
            ids.log.text                   = ""
            ids.log.height                 = 0      # empty log -> nothing to scroll -> no scrollbar
            ids.log_scroll.scroll_y        = 1

        self.download_mode = "video"
        Clock.schedule_once(_update)
        Clock.schedule_once(lambda dt: self.select_platform("youtube"))

    # ─── Browse ───────────────────────────────────────────────
    def browse_folder(self):
        from tkinter import filedialog, Tk
        root = Tk(); root.withdraw()
        folder = filedialog.askdirectory()
        root.destroy()
        if folder:
            Clock.schedule_once(
                lambda dt: self._set_path(folder)
            )

    # ═════════════════════════════════════════════════════════
    #  QUEUE  -  "Add To Queue" button + drag & drop of a .txt
    # ═════════════════════════════════════════════════════════
    def _normalize_link(self, text, allow_any=False):
        """Text -> clean link of a supported site, or None.
        allow_any=True (OTHERS tab) also accepts a link from any other website."""
        text = (text or "").strip()
        if not text:
            return None
        m = re.search(r'https?://\S+', text)
        if m:
            url = m.group(0).rstrip("),;'\"")
        else:
            url = "https://" + text.split()[0]
        if self._detect_platform(url):
            return url
        if allow_any:
            host = (urlparse(url).hostname or "")
            if "." in host:
                return url
        return None

    def _parse_links_file(self, fname, allow_any=False):
        """Read a .txt file (one link per line) -> (valid_links, ignored_count).
        Blank lines and lines starting with # are skipped."""
        with open(fname, "r", encoding="utf-8-sig", errors="replace") as f:
            lines = f.read().splitlines()
        links, ignored = [], 0
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            url = self._normalize_link(line, allow_any)
            if url:
                links.append(url)
            else:
                ignored += 1
        return links, ignored

    def _queue_waiting(self):
        return sum(1 for it in self.queue_items if it["status"] != "DONE")

    def _queue_add(self, links):
        """Append links to the queue -> (added_items, duplicate_items)."""
        active = {it["url"]: it for it in self.queue_items if it["status"] != "DONE"}
        added, dups = [], []
        for url in links:
            if url in active:
                dups.append(active[url])
                continue
            item = {"no": len(self.queue_items) + 1, "url": url, "status": "PENDING"}
            self.queue_items.append(item)
            active[url] = item
            added.append(item)
        return added, dups

    def add_to_queue(self):
        if self.platform_key == "capture":
            self.set_status("Add To Queue is not available in the CAPTURE tab")
            return
        if not self.prefs.get("queue_enabled", True):
            self.set_status("Add To Queue is turned off in Settings")
            return
        ids  = self.root.ids
        text = ids.url.text.strip()
        if not text:
            self.set_status("Paste a link first, then press Add To Queue")
            return
        url = self._normalize_link(text, allow_any=(self.platform_key == "others"))
        if not url:
            self.set_status("Error: not a valid link")
            return
        added, dups = self._queue_add([url])
        if added:
            self.log(f"Queue {added[0]['no']} : {url}")
            if self._queue_running:
                self.set_status(f"Added to queue ({self._queue_waiting()} waiting)")
            else:
                self.set_status(f"Added to queue ({self._queue_waiting()} waiting) - press Download to start")
        else:
            self.set_status(f"Already in the queue as number {dups[0]['no']}")
        # clear the field (the fetched info belonged to that link)
        ids.url.text = ""
        self._urls[self.platform_key] = ""
        if not self._queue_running:
            self.info = self.playlist_info = None
            self.is_playlist       = False
            self.available_heights = None
            self.image_options     = None
            self._clear_thumb()

    def _on_drop_file(self, window, filename, *args):
        if not self.prefs.get("queue_enabled", True):
            self.set_status("Add To Queue is turned off in Settings")
            return
        try:
            path = os.fsdecode(filename)
        except Exception:
            path = str(filename)
        if not path.lower().endswith(".txt"):
            self.set_status("Drop a .txt file with one link per line")
            return
        try:
            links, ignored = self._parse_links_file(path, allow_any=(self.platform_key == "others"))
        except Exception as e:
            self.set_status(f"Error: could not read file ({e})")
            return
        added, dups = self._queue_add(links)
        lines = [f"Queue file : {os.path.basename(path)}"]
        lines += [f"Queue {it['no']} : {it['url']}" for it in added]
        extra = []
        if dups:
            extra.append(f"{len(dups)} already in queue")
        if ignored:
            extra.append(f"{ignored} unsupported line(s) ignored")
        if extra:
            lines.append("  (" + ", ".join(extra) + ")")
        self.log("\n".join(lines))
        if added:
            tail = "" if self._queue_running else " - press Download to start"
            self.set_status(f"{len(added)} link(s) added ({self._queue_waiting()} waiting){tail}")
        else:
            self.set_status("No new valid links found in that file")

    def _sync_download_btn(self):
        """The big button doubles as Download Queue / Stop Queue."""
        try:
            btn = self.root.ids.download_btn
        except Exception:
            return
        if self.platform_key == "capture":
            text = "Capturing..." if self._capturing else "Capture Frames"
        elif self._queue_running:
            text = "Stop Queue"
        elif self._queue_waiting() and not (self.info or self.playlist_info):
            text = f"Download Queue ({self._queue_waiting()})"
        elif self.is_playlist:
            text = "Download Playlist" if self.download_mode == "video" else "Download Playlist Audio"
        else:
            text = self._download_label()
        if btn.text != text:
            btn.text = text

    def start_queue(self):
        if self._queue_running:
            return
        todo = [it for it in self.queue_items if it["status"] != "DONE"]
        if not todo:
            self.set_status("Queue is empty - add links first")
            return
        for it in todo:                        # failed / stopped ones get another try
            it["status"] = "PENDING"
        ids     = self.root.ids
        mode    = self.download_mode           # settings currently shown on the tab
        quality = ids.quality_btn.text.strip()
        path    = self._get_path()
        self._queue_running = True
        self._queue_stop    = False
        threading.Thread(target=self._run_queue, args=(mode, quality, path),
                         daemon=True).start()

    def stop_queue(self):
        if not self._queue_running:
            return
        self._queue_stop = True
        self.set_status("Stopping queue...")

    def _run_queue(self, mode, quality, path):
        done = failed = 0
        try:
            try:
                os.makedirs(path, exist_ok=True)
            except Exception as e:
                self.set_status(f"Invalid path: {e}")
                return

            mode_name = {"audio": "Audio", "image": "Video"}.get(mode, "Video")
            self.log(f"Queue started : {self._queue_waiting()} link(s)")
            self.log(f"Mode / quality: {mode_name} / {quality}")
            self.log(f"Saving to     : {path}")

            while not self._queue_stop:
                # links added while the queue runs are picked up too
                item = next((it for it in self.queue_items if it["status"] == "PENDING"), None)
                if item is None:
                    break
                no = item["no"]
                item["status"] = "DOWNLOADING"
                self.set_status(f"Queue: downloading number {no} ({self._queue_waiting()} left)...")
                self.log(f"--- Queue {no} ---")
                self.log(item["url"])
                self.set_progress(0)
                try:
                    self._queue_download_one(item["url"], path, mode, quality)
                    item["status"] = "DONE"
                    done += 1
                    self.log(f"Queue {no} : done ✓")
                except QueueStopped:
                    item["status"] = "STOPPED"
                    break
                except Exception as e:
                    if self._queue_stop:
                        item["status"] = "STOPPED"
                        break
                    item["status"] = "FAILED"
                    failed += 1
                    self.log(f"  ✗ Queue {no} failed: {e}")

            left = sum(1 for it in self.queue_items if it["status"] in ("PENDING", "STOPPED"))
            if self._queue_stop:
                self.set_status(f"Queue stopped - {done} done, {failed} failed, {left} not run")
            else:
                self.set_progress(100)
                self.set_status(f"Queue finished - {done} done, {failed} failed ✓")
            summary = f"{done} done  |  {failed} failed  |  {left} not run"
            Clock.schedule_once(lambda dt: self._show_done_dialog("queue", summary, path), 0.3)
        finally:
            self._queue_running    = False
            self._queue_stop       = False
            self._mode_override    = None
            self._quality_override = None
            self._pl_total = 0
            self._pl_idx   = 0
            self.info              = None
            self.playlist_info     = None
            self.is_playlist       = False
            self.available_heights = None
            self.image_options     = None
            self._clear_thumb()
            Clock.schedule_once(lambda dt: setattr(self.root.ids.pct_label, "text", ""), 0.4)

    def _queue_quality(self, mode, text, heights):
        """Pick the quality for one link from the tab's choice. If that exact
        height does not exist for this video, use the next lower one (or Best)."""
        if mode == "audio":
            return text if text in AUDIO_FORMATS else "MP3"
        m = re.fullmatch(r'(\d+)p', text or "")
        if not m:
            return "Best"
        if heights is None:                  # playlist: sizes unknown
            return text
        want = int(m.group(1))
        if want in heights:
            return text
        lower = [h for h in heights if h <= want]
        if lower:
            self.log(f"  {text} not available - using {max(lower)}p")
            return f"{max(lower)}p"
        self.log(f"  {text} not available - using Best")
        return "Best"

    def _queue_download_one(self, url, path, mode, quality):
        """Fetch info for one queued link and download it with the same
        routines the normal Download button uses."""
        platform = self._detect_platform(url) or "others"   # links without a tab belong to OTHERS

        self.info = self.playlist_info = None
        self.is_playlist       = False
        self.available_heights = None
        self.image_options     = None
        self._mode_override    = None
        self._quality_override = None

        # ── OTHERS (any other website) ──
        if platform == "others":
            self._queue_others_one(url, path, mode, quality)
            return

        # ── playlist ──
        if self._is_playlist_url(url):
            eff = "audio" if (mode == "audio" and platform != "pinterest") else "video"
            pl = self._extract_info(url, download=False,
                                    extra_opts={"extract_flat": "in_playlist", "noplaylist": False})
            self.is_playlist   = True
            self.playlist_info = pl
            self._mode_override    = eff
            self._quality_override = self._queue_quality(eff, quality, None)
            self.log(f"Playlist : {pl.get('title', 'Untitled')}")
            self._download_playlist(path, show_dialog=False)
            return

        # ── single link ──
        is_pin = self._is_pinterest_url(url)
        info = self._fetch_pinterest_info(url) if is_pin else self._extract_info(url, download=False)
        self.info = info
        self.log(f"Title    : {info.get('title') or '(untitled)'}")

        if info.get("_is_image"):                       # Pinterest image pin
            self.image_options     = self._probe_image_options(info)
            self._mode_override    = "image"
            self._quality_override = self.image_options[0][0]     # largest size
            self._download_pinterest_image(path, info, show_dialog=False)
            return

        eff = "audio" if (mode == "audio" and not is_pin) else "video"
        heights = self._heights_from_info(info)
        self.available_heights = heights
        self._mode_override    = eff
        self._quality_override = self._queue_quality(eff, quality, heights)

        if info.get("_is_pinterest"):
            self._download_pinterest_video(path, info, show_dialog=False)
        elif eff == "audio":
            self._download_audio(path, info, show_dialog=False)
        else:
            self._download_video(path, info, show_dialog=False)


if __name__ == "__main__":
    App().run()