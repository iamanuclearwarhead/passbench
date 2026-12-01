# Build this PKGBUILD from the Passbench source checkout.
# Maintainer: Passbench contributors
pkgname=passbench
pkgver=1.0.0
pkgrel=1
pkgdesc='Privacy-focused typing benchmark for dedicated practice phrases'
url='https://github.com/iamanuclearwarhead/passbench'
arch=('any')
license=('GPL-3.0-or-later')
depends=('python>=3.10')
makedepends=('python-pip' 'python-setuptools' 'python-installer')

build() {
  python -m pip wheel --no-deps --no-build-isolation --wheel-dir "$srcdir/wheels" "$startdir"
}

package() {
  python -m installer --no-compile-bytecode --destdir="$pkgdir" "$srcdir"/wheels/*.whl
  install -Dm644 "$startdir/man/passbench.1" "$pkgdir/usr/share/man/man1/passbench.1"
  install -Dm644 "$startdir/LICENSE" "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
  install -Dm644 "$startdir/completions/passbench.bash" "$pkgdir/usr/share/bash-completion/completions/passbench"
  install -Dm644 "$startdir/completions/passbench.fish" "$pkgdir/usr/share/fish/vendor_completions.d/passbench.fish"
  install -Dm644 "$startdir/completions/passbench.zsh" "$pkgdir/usr/share/zsh/site-functions/_passbench"
}
