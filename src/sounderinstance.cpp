#include "sounderinstance.h"

#include "stationdefaults.h"

#include <QDir>
#include <QFile>
#include <QRegularExpression>
#include <QSettings>
#include <QTemporaryDir>

namespace {

bool copySettings(const QString &source, const QString &destination)
{
    if (QFile::exists(destination))
        return true;
    if (!QFile::copy(source, destination))
        return QFile::exists(destination);
    return QFile::setPermissions(destination, QFile::ReadOwner | QFile::WriteOwner);
}

}

SounderInstance::SounderInstance(const QString &name, const QString &home, const QString &defaultsDir)
    : m_name(name),
      m_root(home + QStringLiteral("/.config/dsChirp")),
      m_sharedDefaults(QDir(defaultsDir).filePath(QStringLiteral("ionozond")))
{
}

QString SounderInstance::selectName(const QStringList &arguments, const QString &environment, QString &error)
{
    const QRegularExpression valid(QStringLiteral("\\A[A-Za-z0-9_][A-Za-z0-9_.-]*\\z"));
    const QString option = QStringLiteral("--instance");
    const QString attached = option + QLatin1Char('=');
    QString name = environment;
    error.clear();
    for (int i = 1; i < arguments.size(); ++i) {
        const QString argument = arguments.at(i);
        if (argument == QStringLiteral("--"))
            break;
        if (argument == option)
            name = arguments.value(++i);
        else if (argument.startsWith(attached))
            name = argument.mid(attached.size());
        else
            continue;
        if (!valid.match(name).hasMatch()) {
            error = QStringLiteral("--instance requires a name such as hackrf or lime");
            return QString();
        }
    }
    if (!name.isEmpty() && !valid.match(name).hasMatch()) {
        error = QStringLiteral("IONOZOND_INSTANCE must name a sounder instance such as hackrf or lime");
        return QString();
    }
    return name;
}

bool SounderInstance::isNamed() const { return !m_name.isEmpty(); }
QString SounderInstance::name() const { return m_name; }

QString SounderInstance::unitName() const
{
    return QStringLiteral("ionozond-sounder") + (isNamed() ? QLatin1Char('@') + m_name : QString())
           + QStringLiteral(".service");
}

QString SounderInstance::defaultsPath() const
{
    return isNamed() ? m_sharedDefaults + QLatin1Char('-') + m_name : m_sharedDefaults;
}

QString SounderInstance::serviceSetting(const QString &key) const
{
    if (!isNamed())
        return StationDefaults(m_sharedDefaults).value(key);
    return StationDefaults(defaultsPath()).value(key, StationDefaults(m_sharedDefaults).value(key));
}

QString SounderInstance::settingsDir() const
{
    return isNamed() ? m_root + QStringLiteral("/instances/") + m_name : m_root;
}

QString SounderInstance::configIniPath() const { return settingsDir() + QStringLiteral("/config.ini"); }
QString SounderInstance::scheduleIniPath() const { return settingsDir() + QStringLiteral("/schedule.ini"); }

QString SounderInstance::sounderEnvPath() const
{
    return isNamed() ? QString() : m_root + QStringLiteral("/sounder.env");
}

bool SounderInstance::initializeSettings() const
{
    const QString bundledConfig = QStringLiteral(":/ini/config.ini");
    const QString bundledSchedule = QStringLiteral(":/ini/schedule.ini");
    if (!QDir().mkpath(settingsDir()))
        return false;
    if (!isNamed()) {
        const bool config = copySettings(bundledConfig, configIniPath());
        const bool schedule = copySettings(bundledSchedule, scheduleIniPath());
        return config && schedule;
    }

    const QString mainConfig = m_root + QStringLiteral("/config.ini");
    const QString mainSchedule = m_root + QStringLiteral("/schedule.ini");
    if (!copySettings(QFile::exists(mainSchedule) ? mainSchedule : bundledSchedule, scheduleIniPath()))
        return false;
    if (QFile::exists(configIniPath()))
        return true;

    QTemporaryDir seed(settingsDir() + QStringLiteral("/.seed-XXXXXX"));
    const QString stagedConfig = seed.filePath(QStringLiteral("config.ini"));
    if (!seed.isValid() || !copySettings(QFile::exists(mainConfig) ? mainConfig : bundledConfig, stagedConfig))
        return false;
    {
        QSettings config(stagedConfig, QSettings::IniFormat);
        config.setValue(QStringLiteral("data_dir"), serviceSetting(QStringLiteral("IONOZOND_ARCHIVE")));
        config.setValue(QStringLiteral("config_file"), serviceSetting(QStringLiteral("IONOZOND_CONFIG")));
        config.sync();
        if (config.status() != QSettings::NoError)
            return false;
    }
    return QFile::rename(stagedConfig, configIniPath()) || QFile::exists(configIniPath());
}
