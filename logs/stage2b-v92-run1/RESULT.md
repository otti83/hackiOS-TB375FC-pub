# v92 (hsa=1: staged system apps union over /Applications + LaunchServices drop; reviewer SIGN-OFF round 6)
- K-apps: union stage 5 status 0; LaunchServices drop 1001 (1 .csstore removed in lsd's container, 1 container looked at), errors 0.
- Home page 0 now shows the staged apps' icons (Clock, Weather, Notes ...): they are registered. mobiletimerd runs.
- Widgets still white: one white widget-sized box appeared on page 0 (not added by the user); no widget extension (appex) exec in the run; chronod, WidgetRenderer_Default start as before.
- Paging: 51.1 fps, a ~233 ms gap in every "back" second (the white widget is back on the page; cf. widget-free run3 57 fps).
