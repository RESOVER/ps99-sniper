/* PS99 Sniper for macOS - the app's front door.
 *
 * "PS99 Sniper.app" is this small program plus the engine ("PS99 Sniper Core.app", the real macro) inside it.
 * macOS gives the Accessibility / Screen Recording permissions to THIS app, and anything it starts is covered by
 * them. Updates never touch this app: a new engine is unpacked into
 *     ~/Library/Application Support/PS99 Sniper/runtime/<version>/
 * and named in runtime/current.txt. So the permissions you gave once stay valid through every update.
 *
 * What it does:
 *   1. pick the engine: the updated one if it is at least as new as the one inside the app, else the built-in one
 *   2. run it (passing on any arguments) and wait
 *   3. exit code 75 = "I installed an update, start me again": go back to 1 (without the arguments)
 *   4. an updated engine that crashes right away -> fall back to the built-in one
 */
#include <errno.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

#define CORE "PS99 Sniper Core.app/Contents/MacOS/PS99 Sniper Core"
#define RESTART 75

static pid_t child = 0;

static void forward(int sig) {
    if (child > 0) kill(child, sig);
}

static void read_first_line(const char *path, char *out, size_t n) {
    out[0] = 0;
    FILE *f = fopen(path, "r");
    if (!f) return;
    if (fgets(out, (int)n, f)) out[strcspn(out, "\r\n \t")] = 0;
    fclose(f);
}

/* "1.0.40" vs "1.0.39": <0, 0, >0 */
static int vercmp(const char *a, const char *b) {
    while (*a || *b) {
        long x = strtol(a, (char **)&a, 10), y = strtol(b, (char **)&b, 10);
        if (x != y) return x < y ? -1 : 1;
        while (*a && (*a < '0' || *a > '9')) a++;
        while (*b && (*b < '0' || *b > '9')) b++;
    }
    return 0;
}

static int executable(const char *p) {
    struct stat st;
    return stat(p, &st) == 0 && S_ISREG(st.st_mode) && access(p, X_OK) == 0;
}

int main(int argc, char **argv) {
    char exe[PATH_MAX], real[PATH_MAX], res[PATH_MAX + 64], builtin[PATH_MAX * 2], bver[64], tmp[PATH_MAX * 2];
    uint32_t size = sizeof exe;
    if (_NSGetExecutablePath(exe, &size) != 0 || !realpath(exe, real)) {
        fprintf(stderr, "PS99 Sniper: can't find myself\n");
        return 1;
    }
    char *slash = strrchr(real, '/');                       /* .../PS99 Sniper.app/Contents/MacOS/PS99 Sniper */
    *slash = 0;
    snprintf(res, sizeof res, "%s/../Resources", real);
    snprintf(builtin, sizeof builtin, "%s/%s", res, CORE);
    snprintf(tmp, sizeof tmp, "%s/runtime-version.txt", res);
    read_first_line(tmp, bver, sizeof bver);

    const char *home = getenv("HOME");
    char rt[PATH_MAX + 128];
    snprintf(rt, sizeof rt, "%s/Library/Application Support/PS99 Sniper/runtime", home ? home : "/tmp");

    signal(SIGTERM, forward);
    signal(SIGINT, forward);
    signal(SIGHUP, forward);

    int use_args = 1, avoid_updated = 0;
    for (int round = 0; round < 30; round++) {
        char cur[64], updated[PATH_MAX * 2], chosen[PATH_MAX * 2];
        snprintf(tmp, sizeof tmp, "%s/current.txt", rt);
        read_first_line(tmp, cur, sizeof cur);
        snprintf(updated, sizeof updated, "%s/%s/%s", rt, cur, CORE);
        int is_updated = !avoid_updated && cur[0] && executable(updated) && vercmp(cur, bver) >= 0;
        snprintf(chosen, sizeof chosen, "%s", is_updated ? updated : builtin);
        if (!executable(chosen)) {
            fprintf(stderr, "PS99 Sniper: engine missing (%s)\n", chosen);
            return 1;
        }

        char **args = calloc((size_t)argc + 1, sizeof(char *));
        args[0] = chosen;
        int n = 1;
        if (use_args)
            for (int i = 1; i < argc; i++)
                if (strncmp(argv[i], "-psn_", 5) != 0) args[n++] = argv[i];   /* (old Finder launch argument) */
        args[n] = NULL;

        setenv("PS99_LAUNCHER", exe, 1);                    /* the engine knows it can restart through us */
        setenv("PS99_BUILTIN_VERSION", bver, 1);
        time_t t0 = time(NULL);
        int rc = posix_spawn(&child, chosen, NULL, NULL, args, environ);
        free(args);
        if (rc != 0) {
            fprintf(stderr, "PS99 Sniper: couldn't start %s (%s)\n", chosen, strerror(rc));
            if (is_updated) { avoid_updated = 1; continue; }
            return 1;
        }
        int status = 0;
        while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
        child = 0;
        if (WIFEXITED(status) && WEXITSTATUS(status) == RESTART) {
            use_args = 0;                                   /* after an update: just open the app */
            avoid_updated = 0;
            continue;
        }
        if (is_updated && WIFSIGNALED(status) && time(NULL) - t0 < 8) {
            fprintf(stderr, "PS99 Sniper: the updated engine crashed on start - using the built-in one\n");
            avoid_updated = 1;
            use_args = 0;
            continue;
        }
        return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
    }
    return 1;
}
