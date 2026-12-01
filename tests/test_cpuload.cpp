#include "../src/cpuload.h"

#include <QFile>
#include <QTemporaryDir>
#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static void put(const QString &path, const char *text)
{
    QFile file(path);
    file.open(QIODevice::WriteOnly | QIODevice::Truncate);
    file.write(text);
}

static bool busyTimeBetweenReadingsGivesTheLoad()
{
    QTemporaryDir dir;
    const QString path = dir.filePath(QLatin1String("stat"));
    put(path, "cpu  4100 37 1900 81000 220 0 51 0 0 0\ncpu0 1 1 1 1\n");
    CpuLoad load(path);
    put(path, "cpu  4400 37 2000 81600 220 0 51 0 0 0\ncpu0 1 1 1 1\n");
    return check(qAbs(load.sample() - 40.0) < 1e-9, "Busy time between readings did not give 40 %");
}

static bool anUnreadableFileGivesNoLoad()
{
    QTemporaryDir dir;
    CpuLoad load(dir.filePath(QLatin1String("absent-stat")));
    return check(load.sample() < 0.0, "Unreadable stat file gave a load");
}

int main()
{
    const bool results[] = {
        busyTimeBetweenReadingsGivesTheLoad(),
        anUnreadableFileGivesNoLoad(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_cpuload: all passed\n");
    return 0;
}
