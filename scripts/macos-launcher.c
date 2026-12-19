/* Mach-O launcher stub for Stellar Text.app.
 *
 * Why this exists: current macOS refuses to launch an application bundle
 * whose CFBundleExecutable is a shell script — LaunchServices rejects the
 * bundle before the script ever runs (error -10669). So the bundle's main
 * executable is this tiny compiled program instead: it resolves its own
 * location inside the bundle and execs the bundled CPython on the bundled
 * main.py, forwarding any arguments (e.g. `open StellarText.app --args f.txt`).
 *
 * Bundle layout this relies on (built by scripts/build-macos.sh):
 *   Contents/MacOS/StellarText                    <- this program
 *   Contents/Resources/python/bin/python3         <- bundled CPython
 *   Contents/Resources/stellar-text/main.py       <- app source
 *
 * Built with: cc -Os -o Contents/MacOS/StellarText scripts/macos-launcher.c
 * (requires the Xcode Command Line Tools).
 */

#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define EX_FAILURE 70 /* sysexits.h EX_SOFTWARE */

int main(int argc, char **argv) {
    char exe_path[PATH_MAX];
    uint32_t size = sizeof(exe_path);
    if (_NSGetExecutablePath(exe_path, &size) != 0) {
        fprintf(stderr, "Stellar Text: cannot resolve executable path\n");
        return EX_FAILURE;
    }

    /* Resolve symlinks so dirname() yields the real Contents/MacOS
     * directory, even when the app was launched through a symlink. */
    char resolved[PATH_MAX];
    if (realpath(exe_path, resolved) == NULL) {
        perror("Stellar Text: realpath");
        return EX_FAILURE;
    }

    /* dirname() may modify its argument — work on a copy. */
    char macos_dir[PATH_MAX];
    snprintf(macos_dir, sizeof(macos_dir), "%s", resolved);
    char *dir = dirname(macos_dir); /* <bundle>/Contents/MacOS */

    char python[PATH_MAX], script[PATH_MAX];
    snprintf(python, sizeof(python), "%s/../Resources/python/bin/python3", dir);
    snprintf(script, sizeof(script), "%s/../Resources/stellar-text/main.py", dir);

    /* argv layout for the interpreter: [python3, main.py, <args...>, NULL] */
    char **args = calloc((size_t)argc + 2, sizeof(char *));
    if (args == NULL) {
        perror("Stellar Text: calloc");
        return EX_FAILURE;
    }
    args[0] = python;
    args[1] = script;
    for (int i = 1; i < argc; i++) {
        args[i + 1] = argv[i];
    }
    args[argc + 1] = NULL;

    execv(python, args);

    /* execv only returns on failure. */
    perror("Stellar Text: could not exec the bundled Python");
    return EX_FAILURE;
}