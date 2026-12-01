#include "../src/shmscratch.h"

#include <QCoreApplication>
#include <QFile>
#include <QTemporaryDir>
#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static void put(const QTemporaryDir &dir, const QString &name)
{
    QFile file(dir.filePath(name));
    file.open(QIODevice::WriteOnly);
    file.write("cs8");
}

static bool scratchOfAGoneProcessIsStale()
{
    QTemporaryDir dir;
    put(dir, QLatin1String("hackrf-987654321.cs8"));
    put(dir, QLatin1String("hackrf-987654321.log"));
    return check(ShmScratch(dir.path()).stale() == 2, "Scratch of a gone process was not stale");
}

static bool scratchOfALiveProcessIsNotStale()
{
    QTemporaryDir dir;
    put(dir, QString(QLatin1String("hackrf-%1.cs8")).arg(QCoreApplication::applicationPid()));
    return check(ShmScratch(dir.path()).stale() == 0, "Scratch of a live process was stale");
}

static bool otherFilesAreNotScratch()
{
    QTemporaryDir dir;
    put(dir, QLatin1String("pulse-shm-2251799813"));
    put(dir, QLatin1String("hackrf-x81.cs8"));
    return check(ShmScratch(dir.path()).stale() == 0, "Other files were taken for scratch");
}

static bool aMountedDirectoryGivesItsUse()
{
    QTemporaryDir dir;
    return check(ShmScratch(dir.path()).percent() >= 0, "Mounted directory did not give its use");
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const bool results[] = {
        scratchOfAGoneProcessIsStale(),
        scratchOfALiveProcessIsNotStale(),
        otherFilesAreNotScratch(),
        aMountedDirectoryGivesItsUse(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_shmscratch: all passed\n");
    return 0;
}
