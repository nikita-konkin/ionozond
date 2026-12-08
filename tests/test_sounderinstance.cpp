#include "../src/sounderinstance.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QSettings>
#include <QTemporaryDir>

#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok)
        std::printf("FAIL: %s\n", message);
    return ok;
}

static bool selection()
{
    const QStringList app{QStringLiteral("ionozond")};
    const QString hackrf = QStringLiteral("hackrf");
    const QString lime = QStringLiteral("lime");
    QString error;
    bool ok = check(SounderInstance::selectName(app, QString(), error).isEmpty() && error.isEmpty(),
                    "No selection should use the main unit");
    ok &= check(SounderInstance::selectName(app, lime, error) == lime && error.isEmpty(),
                "The environment should select an instance");
    ok &= check(SounderInstance::selectName(app + QStringList{QStringLiteral("--instance"), hackrf},
                                           lime, error) == hackrf && error.isEmpty(),
                "The command line should override the environment");
    ok &= check(SounderInstance::selectName(app + QStringList{QStringLiteral("--instance=hackrf")},
                                           lime, error) == hackrf && error.isEmpty(),
                "An attached option value should select an instance");
    SounderInstance::selectName(app + QStringList{QStringLiteral("--instance")}, lime, error);
    ok &= check(!error.isEmpty(), "A missing option value should be rejected");
    SounderInstance::selectName(app + QStringList{QStringLiteral("--instance=")}, lime, error);
    ok &= check(!error.isEmpty(), "An empty option value should be rejected");
    SounderInstance::selectName(app, QStringLiteral("../hackrf"), error);
    return check(!error.isEmpty(), "Path traversal should be rejected") && ok;
}

static bool writeFile(const QString &path, const QByteArray &contents)
{
    QFile file(path);
    return file.open(QIODevice::WriteOnly) && file.write(contents) == contents.size();
}

static bool settings()
{
    QTemporaryDir dir;
    const SounderInstance main(QString(), dir.path(), dir.path());
    const SounderInstance hackrf(QStringLiteral("hackrf"), dir.path(), dir.path());
    const SounderInstance lime(QStringLiteral("lime"), dir.path(), dir.path());
    if (!dir.isValid() || !main.initializeSettings()
            || !writeFile(main.configIniPath(), "data_dir=/archive/main\nconfig_file=/shared/main.py\nfft_count_index=3\n")
            || !writeFile(main.scheduleIniPath(), "[NIC2]\nf0=7.5\n")
            || !writeFile(main.defaultsPath(), "IONOZOND_CONFIG=/shared/main.py\nRADIO_ADDR=192.0.2.1\n")
            || !writeFile(hackrf.defaultsPath(), "IONOZOND_ARCHIVE=\"/archive/hack rf/\"\nSOUNDER_RECEIVER=hackrf\n")
            || !writeFile(lime.defaultsPath(), "IONOZOND_ARCHIVE=/archive/lime\nSOUNDER_RECEIVER=soapy-lime\n"
                                               "IONOZOND_CONFIG=/separate/lime.py\n"))
        return check(false, "Could not set up the settings fixture");
    bool ok = check(main.unitName() == QStringLiteral("ionozond-sounder.service")
                        && main.configIniPath() == dir.filePath(QStringLiteral(".config/dsChirp/config.ini"))
                        && main.scheduleIniPath() == dir.filePath(QStringLiteral(".config/dsChirp/schedule.ini"))
                        && main.sounderEnvPath() == dir.filePath(QStringLiteral(".config/dsChirp/sounder.env")),
                    "Main unit and settings paths should stay compatible");
    ok &= check(hackrf.unitName() == QStringLiteral("ionozond-sounder@hackrf.service")
                    && hackrf.sounderEnvPath().isEmpty() && lime.sounderEnvPath().isEmpty(),
                "Instance windows should address their unit and have no console environment file");
    ok &= check(hackrf.serviceSetting(QStringLiteral("RADIO_ADDR")) == QStringLiteral("192.0.2.1")
                    && lime.serviceSetting(QStringLiteral("SOUNDER_RECEIVER")) == QStringLiteral("soapy-lime"),
                "Instance defaults should override and inherit shared service settings");
    if (!hackrf.initializeSettings() || !lime.initializeSettings())
        return check(false, "Could not initialize instance settings");

    QSettings original(main.configIniPath(), QSettings::IniFormat);
    QSettings usb(hackrf.configIniPath(), QSettings::IniFormat);
    QSettings other(lime.configIniPath(), QSettings::IniFormat);
    QSettings schedule(hackrf.scheduleIniPath(), QSettings::IniFormat);
    ok &= check(usb.fileName() == dir.filePath(QStringLiteral(".config/dsChirp/instances/hackrf/config.ini"))
                    && usb.value(QStringLiteral("fft_count_index")).toInt() == 3
                    && usb.value(QStringLiteral("data_dir")).toString() == QStringLiteral("/archive/hack rf/")
                    && usb.value(QStringLiteral("config_file")).toString() == QStringLiteral("/shared/main.py")
                    && other.value(QStringLiteral("data_dir")).toString() == QStringLiteral("/archive/lime")
                    && other.value(QStringLiteral("config_file")).toString() == QStringLiteral("/separate/lime.py")
                    && schedule.value(QStringLiteral("NIC2/f0")).toString() == QStringLiteral("7.5"),
                "Each instance should inherit main settings with its own service defaults");
    usb.setValue(QStringLiteral("data_dir"), QStringLiteral("/archive/custom"));
    usb.sync();
    schedule.setValue(QStringLiteral("NIC2/f0"), QStringLiteral("8"));
    schedule.sync();
    QSettings mainSchedule(main.scheduleIniPath(), QSettings::IniFormat);
    QSettings limeSchedule(lime.scheduleIniPath(), QSettings::IniFormat);
    ok &= check(hackrf.initializeSettings()
                    && usb.value(QStringLiteral("data_dir")).toString() == QStringLiteral("/archive/custom")
                    && original.value(QStringLiteral("data_dir")).toString() == QStringLiteral("/archive/main")
                    && mainSchedule.value(QStringLiteral("NIC2/f0")).toString() == QStringLiteral("7.5")
                    && limeSchedule.value(QStringLiteral("NIC2/f0")).toString() == QStringLiteral("7.5"),
                "Reopening or editing an instance should preserve every other window's settings");
    return ok;
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const bool selected = selection();
    if (!settings() || !selected)
        return 1;
    std::printf("test_sounderinstance: all passed\n");
    return 0;
}
