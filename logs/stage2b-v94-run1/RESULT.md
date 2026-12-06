# v94 (mpl bit 1024: plug-in os_log hook in WidgetRenderer_Default / SpringBoard) — userland logs reached the console (344 ol rows)
- WidgetRenderer: "Extension point com.apple.widgetkit-extension not in the binding map, scanning all extension points", then
  "Content load failed ... extensionNotFound(com.apple.weather::com.apple.weather.widget)" (same for Reminders, News, Maps): the staged apps are
  registered (icons) but their WidgetKit extensions are not known to ExtensionKit / PlugInKit.
- Photos (a sealed /Applications app): the extension is found, but "Using url file:///private/var/mobile/Containers/Data/PluginKitPlugin/<uuid>/SystemData/
  com.apple.chrono/timelines/com.apple.mobileslideshow.PhotosReliveWidget/..." has no archive: no timeline was ever produced (no widget extension process exec in the run).
- SpringBoard: only scene / extension-process bookkeeping; nothing failing about widgets.
- v93 os_log mirror of chronod / pkd (OS_ACTIVITY_DT_MODE): files published and opened, 0 bytes: that mirror does not work here.
