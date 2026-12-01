#include "../src/archiveday.h"

#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QTemporaryDir>
#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static void put(const QTemporaryDir &dir, const char *name, int age, int size = 7)
{
    QFile file(dir.filePath(QLatin1String(name)));
    file.open(QIODevice::WriteOnly);
    file.write(QByteArray(size, 'x'));
    file.flush();
    file.setFileTime(QDateTime::currentDateTimeUtc().addSecs(-age), QFileDevice::FileModificationTime);
}

static ArchiveDay day(const QTemporaryDir &dir)
{
    return ArchiveDay(dir.path(), QDateTime::currentDateTimeUtc());
}

static bool soundingsWithASidecarAreCounted()
{
    QTemporaryDir dir;
    put(dir, "NIC1_20261201_101010.lfp", 9000);
    put(dir, "NIC1_20261201_101510.lfs", 8700);
    put(dir, "NIC1_20261201_101510.lfp", 8690);
    put(dir, "NIC1_20261201_102010.lfs", 20);
    return check(day(dir).count() == 2, "Soundings with a sidecar were not counted as two");
}

static bool filesOfOtherKindsAreNotCounted()
{
    QTemporaryDir dir;
    put(dir, "NIC1_20261201_101010.lfp", 9000);
    put(dir, "lfm_ionogram-NIC1-zbook-ch0-000-1795003810.00.h5", 9000);
    put(dir, "chirp.log", 30);
    return check(day(dir).count() == 1, "Files of other kinds were counted");
}

static bool aPartialCaptureIsAFailure()
{
    QTemporaryDir dir;
    put(dir, "NIC1_20261201_101010.lfs.partial", 9000);
    put(dir, "NIC1_20261201_101510.lfp", 8700);
    return check(day(dir).failures() == 1, "Partial capture was not a failure");
}

static bool aStaleCaptureWithoutSidecarIsAFailure()
{
    QTemporaryDir dir;
    put(dir, "Ro-7_20261201_034500.lfs", 1500);
    return check(day(dir).failures() == 1, "Stale capture without sidecar was not a failure");
}

static bool aCaptureStillBeingWrittenIsNoFailure()
{
    QTemporaryDir dir;
    put(dir, "Ro-7_20261201_034500.lfs", 40);
    return check(day(dir).failures() == 0, "Capture still being written was a failure");
}

static bool aCaptureWithItsSidecarIsNoFailure()
{
    QTemporaryDir dir;
    put(dir, "Ro-7_20261201_034500.lfs", 5000);
    put(dir, "Ro-7_20261201_034500.lfp", 4990);
    return check(day(dir).failures() == 0, "Capture with its sidecar was a failure");
}

static bool theLatestSkipsTheSoundingBeingRecorded()
{
    QTemporaryDir dir;
    put(dir, "NIC1_20261201_101010.lfp", 400);
    put(dir, "NIC1_20261201_101510.lfs", 5);
    return check(day(dir).latest(QString()).endsWith(QLatin1String("/NIC1_20261201_101010")),
                 "Latest did not skip the sounding being recorded");
}

static bool theLatestIncludesAFailure()
{
    QTemporaryDir dir;
    put(dir, "NIC1_20261201_101010.lfp", 900);
    put(dir, "NIC1_20261201_101510.lfs.partial", 500);
    return check(day(dir).latest(QString()).endsWith(QLatin1String("/NIC1_20261201_101510")),
                 "Latest did not include a failure");
}

static bool theLatestOfAStationIgnoresOthers()
{
    QTemporaryDir dir;
    put(dir, "NIC4_280_20261201_101010.lfp", 900);
    put(dir, "NIC4_20261201_100510.lfp", 1200);
    put(dir, "NIC4_280_20261201_101510.lfp", 600);
    return check(day(dir).latest(QLatin1String("NIC4")).endsWith(QLatin1String("/NIC4_20261201_100510")),
                 "Latest of a station did not ignore others");
}

static bool theLatestOfAnEmptyDayIsEmpty()
{
    QTemporaryDir dir;
    return check(day(dir).latest(QString()).isEmpty(), "Latest of an empty day was not empty");
}

static bool aSoundingLeftAsPartialIsFailed()
{
    QTemporaryDir dir;
    put(dir, "NIC1_20261201_101510.lfs.partial", 500);
    return check(day(dir).failed(dir.filePath(QLatin1String("NIC1_20261201_101510"))),
                 "Sounding left as partial was not failed");
}

static bool theBytesWrittenAreSummed()
{
    QTemporaryDir dir;
    put(dir, "NIC1_20261201_101010.lfs", 900, 3071);
    put(dir, "NIC1_20261201_101010.lfp", 890, 517);
    put(dir, "lfm_ionogram-NIC1-zbook-ch0-000-1795003810.00.h5", 880, 1229);
    return check(day(dir).bytes() == 4817, "Bytes written were not summed");
}

static bool aMissingDirectoryHoldsNothing()
{
    QTemporaryDir dir;
    return check(ArchiveDay(dir.filePath(QLatin1String("2026.12.02")), QDateTime::currentDateTimeUtc()).count() == 0,
                 "Missing directory did not hold nothing");
}

static bool aDayWithoutAPathDontReadTheWorkingDirectory()
{
    QTemporaryDir dir;
    put(dir, "NIC3_20261201_131510.lfp", 4000);
    const QString home = QDir::currentPath();
    QDir::setCurrent(dir.path());
    const int found = ArchiveDay(QString(), QDateTime::currentDateTimeUtc()).count();
    QDir::setCurrent(home);
    return check(found == 0, "A day without a path read the working directory");
}

int main()
{
    const bool results[] = {
        aDayWithoutAPathDontReadTheWorkingDirectory(),
        soundingsWithASidecarAreCounted(),
        filesOfOtherKindsAreNotCounted(),
        aPartialCaptureIsAFailure(),
        aStaleCaptureWithoutSidecarIsAFailure(),
        aCaptureStillBeingWrittenIsNoFailure(),
        aCaptureWithItsSidecarIsNoFailure(),
        theLatestSkipsTheSoundingBeingRecorded(),
        theLatestIncludesAFailure(),
        theLatestOfAStationIgnoresOthers(),
        theLatestOfAnEmptyDayIsEmpty(),
        aSoundingLeftAsPartialIsFailed(),
        theBytesWrittenAreSummed(),
        aMissingDirectoryHoldsNothing(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_archiveday: all passed\n");
    return 0;
}
