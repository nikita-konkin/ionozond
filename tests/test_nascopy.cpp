#include "../src/nascopy.h"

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

static void put(const QString &path, int age)
{
    QDir().mkpath(QFileInfo(path).path());
    QFile file(path);
    file.open(QIODevice::WriteOnly);
    file.write("lfp");
    file.flush();
    file.setFileTime(QDateTime::currentDateTimeUtc().addSecs(-age), QFileDevice::FileModificationTime);
}

static bool theNewestCopyOfTodayGivesTheLastSync()
{
    QTemporaryDir dir;
    put(dir.filePath(QLatin1String("nas/2026.12.01/NIC1_20261201_101010.lfp")), 5400);
    put(dir.filePath(QLatin1String("nas/2026.12.01/NIC1_20261201_101510.lfp")), 3600);
    return check(qAbs(NasCopy(dir.filePath(QLatin1String("nas")), QLatin1String("2026.12.01")).last()
                          .secsTo(QDateTime::currentDateTimeUtc()) - 3600) < 5,
                 "Newest copy of today did not give the last sync");
}

static bool aDestinationOnAnotherHostIsUnknown()
{
    return check(!NasCopy(QLatin1String("samsung@nas:/volume1/ionozond"), QLatin1String("2026.12.01")).last().isValid(),
                 "Destination on another host was not unknown");
}

static bool anEmptyDestinationIsUnknown()
{
    QTemporaryDir dir;
    return check(NasCopy(QString(), QLatin1String("2026.12.01")).pending(dir.path()) < 0,
                 "Empty destination was not unknown");
}

static bool productsNotOnTheNasArePending()
{
    QTemporaryDir dir;
    put(dir.filePath(QLatin1String("local/NIC1_20261201_101010.lfp")), 900);
    put(dir.filePath(QLatin1String("local/lfm_ionogram-NIC1-zbook-ch0-000-1795003810.00.h5")), 900);
    put(dir.filePath(QLatin1String("local/NIC1_20261201_101010.lfs")), 900);
    put(dir.filePath(QLatin1String("nas/2026.12.01/NIC1_20261201_101010.lfp")), 900);
    return check(NasCopy(dir.filePath(QLatin1String("nas")), QLatin1String("2026.12.01"))
                         .pending(dir.filePath(QLatin1String("local"))) == 1,
                 "Products not on the NAS were not counted as one pending");
}

static bool aProductWaitingOverTwoHoursPutsTheNasBehind()
{
    QTemporaryDir dir;
    put(dir.filePath(QLatin1String("local/NIC1_20261201_081010.lfp")), 7300);
    QDir().mkpath(dir.filePath(QLatin1String("nas/2026.12.01")));
    return check(NasCopy(dir.filePath(QLatin1String("nas")), QLatin1String("2026.12.01"))
                     .behind(dir.filePath(QLatin1String("local")), QDateTime::currentDateTimeUtc()),
                 "Product waiting over two hours did not put the NAS behind");
}

static bool aProductWaitingLessThanAnHourDoesNotPutTheNasBehind()
{
    QTemporaryDir dir;
    put(dir.filePath(QLatin1String("local/NIC1_20261201_101010.lfp")), 3000);
    QDir().mkpath(dir.filePath(QLatin1String("nas/2026.12.01")));
    return check(!NasCopy(dir.filePath(QLatin1String("nas")), QLatin1String("2026.12.01"))
                      .behind(dir.filePath(QLatin1String("local")), QDateTime::currentDateTimeUtc()),
                 "Product waiting under an hour put the NAS behind");
}

static bool anOldProductAlreadyCopiedDoesNotPutTheNasBehind()
{
    QTemporaryDir dir;
    put(dir.filePath(QLatin1String("local/NIC1_20261201_041010.lfp")), 20000);
    put(dir.filePath(QLatin1String("nas/2026.12.01/NIC1_20261201_041010.lfp")), 20000);
    return check(!NasCopy(dir.filePath(QLatin1String("nas")), QLatin1String("2026.12.01"))
                      .behind(dir.filePath(QLatin1String("local")), QDateTime::currentDateTimeUtc()),
                 "Old product already copied put the NAS behind");
}

int main()
{
    const bool results[] = {
        theNewestCopyOfTodayGivesTheLastSync(),
        aDestinationOnAnotherHostIsUnknown(),
        anEmptyDestinationIsUnknown(),
        productsNotOnTheNasArePending(),
        aProductWaitingOverTwoHoursPutsTheNasBehind(),
        aProductWaitingLessThanAnHourDoesNotPutTheNasBehind(),
        anOldProductAlreadyCopiedDoesNotPutTheNasBehind(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_nascopy: all passed\n");
    return 0;
}
