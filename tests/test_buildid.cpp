#include "../src/buildid.h"

#include <QFile>
#include <QTemporaryDir>
#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static QString written(const QTemporaryDir &dir, const char *text)
{
    QFile file(dir.filePath(QLatin1String("ionozond.build-id")));
    file.open(QIODevice::WriteOnly);
    file.write(text);
    return file.fileName();
}

static bool aBuildLineGivesItsCommitAndBranch()
{
    QTemporaryDir dir;
    return check(BuildId(written(dir, "9c41e07 on feature-\xc3\xbc, clean, up to date with origin/feature-\xc3\xbc, built 2026-11-29 04:51:37\n")).text()
                     == QString::fromUtf8("9c41e07 · feature-ü"),
                 "Build line did not give its commit and branch");
}

static bool aBuildWithLocalChangesIsMarked()
{
    QTemporaryDir dir;
    return check(BuildId(written(dir, "b7d2a90 on main, local changes, 3 behind origin/main, built 2026-10-02 17:03:11\n")).text()
                     == QString::fromUtf8("b7d2a90 · main · изменён"),
                 "Build with local changes was not marked");
}

static bool aLineOfAnotherShapeIsShownAsItIs()
{
    QTemporaryDir dir;
    return check(BuildId(written(dir, "commit unknown (not a git checkout), built 2026-08-14 09:12:55\n")).text()
                     == QLatin1String("commit unknown (not a git checkout), built 2026-08-14 09:12:55"),
                 "Line of another shape was not shown as it is");
}

static bool aMissingFileGivesADash()
{
    QTemporaryDir dir;
    return check(BuildId(dir.filePath(QLatin1String("absent-7Qx.build-id"))).text() == QString::fromUtf8("—"),
                 "Missing build-id file did not give a dash");
}

int main()
{
    const bool results[] = {
        aBuildLineGivesItsCommitAndBranch(),
        aBuildWithLocalChangesIsMarked(),
        aLineOfAnotherShapeIsShownAsItIs(),
        aMissingFileGivesADash(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_buildid: all passed\n");
    return 0;
}
