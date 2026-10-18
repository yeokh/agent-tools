https://docs.linuxserver.io/images/docker-firefox/
https://docs.linuxserver.io/images/docker-ungoogled-chromium/
https://github.com/ungoogled-software/ungoogled-chromium


# mkdir -p /opt/firefox
# podman run --rm -it --name firefox -p 3001:3001 --shm-size=1g \
    -e PUID=0 -e PGID=0 -v /opt/firefox:/config:Z \
    lscr.io/linuxserver/firefox:latest bash

# podman volume create firefox
# podman run --rm -it --name firefox -p 3001:3001 --shm-size=1g \
    -v firefox:/config \
    lscr.io/linuxserver/firefox:latest bash


# podman run --rm -it --name chromium -p 3001:3001 --shm-size=1gb \
    lscr.io/linuxserver/ungoogled-chromium:latest bash


