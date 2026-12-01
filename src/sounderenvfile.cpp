#include "sounderenvfile.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QRegularExpression>
#include <QSaveFile>
#include <QStringList>

SounderEnvFile::SounderEnvFile(const QString &path)
    : m_path(path)
{
}

bool SounderEnvFile::write(const QString &receiver, const QString &address) const
{
    const QRegularExpression plain(QLatin1String("^[A-Za-z0-9._:\\-]*$"));
    if (!plain.match(receiver).hasMatch() || !plain.match(address).hasMatch())
        return false;
    if (!QDir().mkpath(QFileInfo(m_path).absolutePath()))
        return false;
    QSaveFile file(m_path);
    if (!file.open(QIODevice::WriteOnly | QIODevice::Text))
        return false;
    QString text = QString::fromUtf8(
        "# Written by the ionozond console before it starts ionozond-sounder.service.\n"
        "# The receiver and radio address from its parameters dialog; edit them there.\n"
        "SOUNDER_RECEIVER=%1\n").arg(receiver);
    if (!address.isEmpty())
        text += QString::fromUtf8("RADIO_ADDR=%1\n").arg(address);
    file.write(text.toUtf8());
    return file.commit();
}

QString SounderEnvFile::value(const QString &key) const
{
    QFile file(m_path);
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
        return QString();
    const QStringList lines = QString::fromUtf8(file.readAll()).split(QLatin1Char('\n'));
    for (const QString &line : lines) {
        const QString trimmed = line.trimmed();
        if (trimmed.startsWith(QLatin1Char('#')))
            continue;
        const int eq = trimmed.indexOf(QLatin1Char('='));
        if (eq > 0 && trimmed.left(eq).trimmed() == key)
            return trimmed.mid(eq + 1).trimmed();
    }
    return QString();
}
