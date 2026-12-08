#ifndef SOUNDERINSTANCE_H
#define SOUNDERINSTANCE_H

#include <QStringList>

/** The sounder unit and console settings selected for one window. Named
 * instances take their service settings from the systemd environment files
 * and seed their own console INIs from the main window's settings. */
class SounderInstance final
{
public:
    SounderInstance(const QString &name, const QString &home,
                    const QString &defaultsDir = QStringLiteral("/etc/default"));
    static QString selectName(const QStringList &arguments, const QString &environment, QString &error);

    bool isNamed() const;
    QString name() const;
    QString unitName() const;
    QString defaultsPath() const;
    QString serviceSetting(const QString &key) const;
    QString configIniPath() const;
    QString scheduleIniPath() const;
    QString sounderEnvPath() const;
    bool initializeSettings() const;

private:
    QString settingsDir() const;

    QString m_name;
    QString m_root;
    QString m_sharedDefaults;
};

#endif
