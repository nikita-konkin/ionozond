#include "../src/sounderenvfile.h"

#include <QFile>
#include <QTemporaryDir>
#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static QString text(const QString &path)
{
    QFile file(path);
    file.open(QIODevice::ReadOnly);
    return QString::fromUtf8(file.readAll());
}

static bool aWrittenReceiverIsReadBack()
{
    QTemporaryDir dir;
    const SounderEnvFile file(dir.filePath(QLatin1String("sounder.env")));
    file.write(QLatin1String("hackrf-usrp-time"), QLatin1String("192.168.17.4"));
    return check(file.value(QLatin1String("SOUNDER_RECEIVER")) == QLatin1String("hackrf-usrp-time"),
                 "Written receiver was not read back");
}

static bool aWrittenAddressIsReadBack()
{
    QTemporaryDir dir;
    const SounderEnvFile file(dir.filePath(QLatin1String("sounder.env")));
    file.write(QLatin1String("n210"), QLatin1String("10.40.3.77"));
    return check(file.value(QLatin1String("RADIO_ADDR")) == QLatin1String("10.40.3.77"),
                 "Written address was not read back");
}

static bool anEmptyAddressIsLeftOutOfTheFile()
{
    QTemporaryDir dir;
    const QString path = dir.filePath(QLatin1String("sounder.env"));
    SounderEnvFile(path).write(QLatin1String("n210-gpsdo"), QString());
    return check(!text(path).contains(QLatin1String("RADIO_ADDR")),
                 "Empty address was not left out of the file");
}

static bool anAddressWithASpaceIsRefused()
{
    QTemporaryDir dir;
    return check(!SounderEnvFile(dir.filePath(QLatin1String("sounder.env")))
                      .write(QLatin1String("n210"), QLatin1String("192.168.10.2 X=1")),
                 "Address with a space was not refused");
}

static bool aMissingDirectoryIsCreated()
{
    QTemporaryDir dir;
    const QString path = dir.filePath(QLatin1String("deep/er/sounder.env"));
    SounderEnvFile(path).write(QLatin1String("hackrf"), QLatin1String("192.168.33.9"));
    return check(QFile::exists(path), "Missing directory was not created");
}

static bool aMissingFileReadsAsEmpty()
{
    QTemporaryDir dir;
    return check(SounderEnvFile(dir.filePath(QLatin1String("absent.env")))
                     .value(QLatin1String("RADIO_ADDR")).isEmpty(),
                 "Missing file did not read as empty");
}

static bool aCommentIsNotReadAsAValue()
{
    QTemporaryDir dir;
    const QString path = dir.filePath(QLatin1String("sounder.env"));
    QFile file(path);
    file.open(QIODevice::WriteOnly);
    file.write("# RADIO_ADDR=1.2.3.4\nSOUNDER_RECEIVER=n210\n");
    file.close();
    return check(SounderEnvFile(path).value(QLatin1String("RADIO_ADDR")).isEmpty(),
                 "Comment was read as a value");
}

int main()
{
    const bool results[] = {
        aWrittenReceiverIsReadBack(),
        aWrittenAddressIsReadBack(),
        anEmptyAddressIsLeftOutOfTheFile(),
        anAddressWithASpaceIsRefused(),
        aMissingDirectoryIsCreated(),
        aMissingFileReadsAsEmpty(),
        aCommentIsNotReadAsAValue(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_sounderenvfile: all passed\n");
    return 0;
}
