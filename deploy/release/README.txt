LUMEN -- three steps
====================

1. Install Docker Desktop (if you don't have it) and start it.
   Windows: https://www.docker.com/products/docker-desktop -- pick "WSL 2 backend" during install,
   reboot when it asks. Full instructions + troubleshooting: TEAM_HANDOVER.md in this folder.

2. No internet at the venue? Load the images from this folder first (one-time):
       docker load -i lumen-s9-amd64.tar
   (Intel/AMD laptop -- almost everyone. Apple Silicon Mac: use lumen-s9-arm64.tar instead.)
   Have internet? Skip this -- "docker compose up" pulls the images automatically.

3. Start it:
       Windows: double-click start.bat
       Mac/Linux: ./start.sh
   Then open http://localhost:3000/console in your browser.

   To stop:  double-click stop.bat  (or ./stop.sh)

Full walkthrough, the stage-demo beats, and what to do when something fails: TEAM_HANDOVER.md.
