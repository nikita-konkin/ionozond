#include "../src/logtail.h"

#include <QFile>
#include <QTemporaryDir>
#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static void append(const QString &path, const char *text)
{
    QFile file(path);
    file.open(QIODevice::WriteOnly | QIODevice::Append);
    file.write(text);
}

static bool theFirstReadGivesTheLinesAlreadyThere()
{
    QTemporaryDir dir;
    const QString path = dir.filePath(QLatin1String("chirp.log"));
    append(path, "2026-12-01 19:02:11   GPS locked\n2026-12-01 19:02:13   radio clock set\n");
    return check(LogTail(path, 4096).lines().size() == 2, "First read did not give the lines already there");
}

static bool aLaterReadGivesOnlyTheNewLines()
{
    QTemporaryDir dir;
    const QString path = dir.filePath(QLatin1String("chirp.log"));
    append(path, "2026-12-01 19:02:11   GPS locked\n");
    LogTail tail(path, 4096);
    tail.lines();
    append(path, "2026-12-01 19:40:00   GPS LOST LOCK\n");
    return check(tail.lines() == QStringList(QLatin1String("2026-12-01 19:40:00   GPS LOST LOCK")),
                 "Later read did not give only the new lines");
}

static bool theFirstReadReachesNoFurtherBackThanAsked()
{
    QTemporaryDir dir;
    const QString path = dir.filePath(QLatin1String("chirp.log"));
    append(path, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\nbbbb\n");
    return check(LogTail(path, 10).lines() == QStringList(QLatin1String("bbbb")),
                 "First read reached further back than asked");
}

static bool aHalfWrittenLineWaitsForItsEnd()
{
    QTemporaryDir dir;
    const QString path = dir.filePath(QLatin1String("chirp.log"));
    append(path, "2026-12-01 19:02:11   GPS loc");
    return check(LogTail(path, 4096).lines().isEmpty(), "Half-written line did not wait for its end");
}

static bool aMissingFileGivesNoLines()
{
    QTemporaryDir dir;
    return check(LogTail(dir.filePath(QLatin1String("absent.log")), 4096).lines().isEmpty(),
                 "Missing log gave lines");
}

int main()
{
    const bool results[] = {
        theFirstReadGivesTheLinesAlreadyThere(),
        aLaterReadGivesOnlyTheNewLines(),
        theFirstReadReachesNoFurtherBackThanAsked(),
        aHalfWrittenLineWaitsForItsEnd(),
        aMissingFileGivesNoLines(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_logtail: all passed\n");
    return 0;
}
