#include "../src/stationdefaults.h"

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
    QFile file(dir.filePath(QLatin1String("ionozond")));
    file.open(QIODevice::WriteOnly);
    file.write(text);
    return file.fileName();
}

static bool aPlainValueIsRead()
{
    QTemporaryDir dir;
    return check(StationDefaults(written(dir, "JUMBO=4000\nRADIO_ADDR=10.7.3.41\n")).value(QLatin1String("RADIO_ADDR"))
                     == QLatin1String("10.7.3.41"),
                 "Plain value was not read");
}

static bool oneLayerOfQuotesIsRemoved()
{
    QTemporaryDir dir;
    return check(StationDefaults(written(dir, "  RADIO_ADDR = \"n210-yo.lab\"  \n")).value(QLatin1String("RADIO_ADDR"))
                     == QLatin1String("n210-yo.lab"),
                 "Quotes around the value were not removed");
}

static bool aCommentedLineIsSkipped()
{
    QTemporaryDir dir;
    return check(StationDefaults(written(dir, "#RADIO_ADDR=192.168.10.9\n")).value(QLatin1String("RADIO_ADDR")).isEmpty(),
                 "Commented line was not skipped");
}

static bool aMissingFileGivesNothing()
{
    QTemporaryDir dir;
    return check(StationDefaults(dir.filePath(QLatin1String("absent-kq4"))).value(QLatin1String("RADIO_ADDR")).isEmpty(),
                 "Missing defaults file did not give nothing");
}

int main()
{
    const bool results[] = {
        aPlainValueIsRead(),
        oneLayerOfQuotesIsRemoved(),
        aCommentedLineIsSkipped(),
        aMissingFileGivesNothing(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_stationdefaults: all passed\n");
    return 0;
}
