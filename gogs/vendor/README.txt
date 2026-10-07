Drop a pre-downloaded Gogs release tarball here as gogs.tar.gz.

On a connected machine:

  ./scripts/fetch-vendor.sh

Or:

  curl -fsSL https://github.com/gogs/gogs/releases/download/v0.14.3/gogs_v0.14.3_linux_amd64.tar.gz \
    -o vendor/gogs.tar.gz

When this file is present, image build does not contact GitHub.
The tarball is not installed from the network at runtime.
