#include "../src/lastsounding.h"
#include "../src/lfpfile.h"

#include <QFile>
#include <QTemporaryDir>
#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static QString sidecar(const QTemporaryDir &dir, float muf)
{
    LfpProducts products;
    products.txName = QLatin1String("NIC1");
    products.rxName = QLatin1String("zbook");
    products.startEpochMs = Q_INT64_C(1795003810330);
    products.freqMinMHz = 9.74f;
    products.freqMaxMHz = 34.26f;
    products.mufMHz = muf;
    products.specCount = 2;
    products.specPointCount = 3;
    products.ionogram = QVector<float>(6, 1.0f);
    products.snr = QVector<float>(2, 1.0f);
    products.pdp = QVector<float>(3, 1.0f);
    writeLfp(dir.filePath(QLatin1String("NIC1_20261201_101010.lfp")), products,
             QLatin1String("test_lastsounding"), QLatin1String("1"));
    return dir.filePath(QLatin1String("NIC1_20261201_101010"));
}

static void archive(const QTemporaryDir &dir, const char *name, int size)
{
    QFile file(dir.filePath(QLatin1String(name)));
    file.open(QIODevice::WriteOnly);
    file.write(QByteArray(size, 'h'));
}

static bool theStemGivesTheStation()
{
    QTemporaryDir dir;
    return check(LastSounding(dir.filePath(QLatin1String("NIC4_280_20261201_101010"))).station()
                     == QLatin1String("NIC4_280"),
                 "Stem did not give the station");
}

static bool theStemGivesTheStartTime()
{
    QTemporaryDir dir;
    return check(LastSounding(dir.filePath(QLatin1String("NIC1_20261201_101010"))).start()
                     == QDateTime(QDate(2026, 12, 1), QTime(10, 10, 10), Qt::UTC),
                 "Stem did not give the start time");
}

static bool theSidecarGivesTheMuf()
{
    QTemporaryDir dir;
    return check(LastSounding(sidecar(dir, 14.23f)).detail().startsWith(QString::fromUtf8("МПЧ 14.2\u00a0МГц")),
                 "Sidecar did not give the MUF");
}

static bool aSidecarWithoutMufShowsADash()
{
    QTemporaryDir dir;
    return check(LastSounding(sidecar(dir, -1.0f)).detail().startsWith(QString::fromUtf8("МПЧ —")),
                 "Sidecar without MUF did not show a dash");
}

static bool theArchiveOfTheSoundingGivesItsSize()
{
    QTemporaryDir dir;
    const QString stem = sidecar(dir, 14.23f);
    archive(dir, "lfm_ionogram-NIC1-zbook-ch0-000-1795003810.33.h5", 3250586);
    return check(LastSounding(stem).detail().endsWith(QString::fromUtf8(".h5\u00a03.1\u00a0МБ")),
                 "Archive of the sounding did not give its size");
}

static bool theArchiveOfAnotherSoundingIsIgnored()
{
    QTemporaryDir dir;
    const QString stem = sidecar(dir, 14.23f);
    archive(dir, "lfm_ionogram-NIC1-zbook-ch0-000-1795004110.33.h5", 3250586);
    return check(LastSounding(stem).detail().endsWith(QString::fromUtf8(".h5\u00a0—")),
                 "Archive of another sounding was not ignored");
}

static bool theSidecarGivesTheBand()
{
    QTemporaryDir dir;
    return check(LastSounding(sidecar(dir, 14.23f)).band() == QString::fromUtf8("9.7–34.3 МГц"),
                 "Sidecar did not give the band");
}

static bool noSidecarGivesNoBand()
{
    QTemporaryDir dir;
    return check(LastSounding(dir.filePath(QLatin1String("NIC1_20261201_101010"))).band().isEmpty(),
                 "Missing sidecar gave a band");
}

int main()
{
    const bool results[] = {
        theStemGivesTheStation(),
        theStemGivesTheStartTime(),
        theSidecarGivesTheMuf(),
        aSidecarWithoutMufShowsADash(),
        theArchiveOfTheSoundingGivesItsSize(),
        theArchiveOfAnotherSoundingIsIgnored(),
        theSidecarGivesTheBand(),
        noSidecarGivesNoBand(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_lastsounding: all passed\n");
    return 0;
}
