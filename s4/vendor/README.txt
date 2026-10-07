Drop pre-downloaded build artifacts here. When present, image build uses
them instead of GitHub / npm / PyPI / Ceph download hosts.

On a connected machine:

  ./scripts/fetch-vendor.sh

Expected files (all optional except for a fully disconnected build):

  s4-src.tar.gz          s4 source (GitHub tag archive)
  s5cmd.tar.gz           s5cmd Linux x86_64 release
  ceph-release.asc       Ceph RPM GPG key
  npm-cache.tar.gz       npm cache populated by fetch-vendor.sh
  pip/*.whl              supervisor (and deps) from pip download

The build host still needs a yum source for UBI and ceph-radosgw unless you
point CEPH_REPO_BASE at an internal el9 Reef mirror.
