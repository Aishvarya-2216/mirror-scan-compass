[seccomp.json](seccomp.json) is derived from the [Playwright v1.66.0 Docker profile](https://github.com/microsoft/playwright/blob/v1.66.0/utils/docker/seccomp_profile.json), distributed under [Apache 2.0](LICENSE.playwright).

MIRROR removes the parent capability condition for the chroot system call. This lets the Chromium zygote confine itself inside its own unprivileged user namespace. The kernel still checks privileges there. The container gets zero capabilities, no new privileges and no host access. Do not run on hosts that cannot start a sandboxed browser.
