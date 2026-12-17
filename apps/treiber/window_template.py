import sys

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk


class DriverWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="EarthOS Driver")
        self.set_default_size(500, 400)

        content = Adw.StatusPage(
            icon_name="video-display-symbolic",
            title="EarthOS Driver",
            description="Your graphics card will show up here soon.",
        )

        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        view.set_content(content)
        self.set_content(view)


class DriverApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="de.earthos.Treiber")

    def do_activate(self):
        DriverWindow(self).present()


DriverApp().run(sys.argv)
