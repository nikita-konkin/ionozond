#include "nascopy.h"

#include <QDir>
#include <QFileInfo>

NasCopy::NasCopy(const QString &destination, const QString &day)
    : m_destination(destination), m_day(day)
{
}

bool NasCopy::visible() const
{
    return !m_destination.isEmpty() && QDir(m_destination).exists();
}

QDateTime NasCopy::last() const
{
    if (!visible())
        return QDateTime();
    const QFileInfoList files = QDir(QDir(m_destination).filePath(m_day)).entryInfoList(QDir::Files, QDir::Time);
    return files.isEmpty() ? QDateTime() : files.first().lastModified();
}

QStringList NasCopy::waiting(const QString &local) const
{
    const QDir copy(QDir(m_destination).filePath(m_day));
    QStringList out;
    const QFileInfoList files = QDir(local).entryInfoList(
        QStringList() << QLatin1String("*.h5") << QLatin1String("*.lfp"), QDir::Files);
    for (const QFileInfo &file : files)
        if (!copy.exists(file.fileName()))
            out << file.filePath();
    return out;
}

int NasCopy::pending(const QString &local) const
{
    return visible() ? waiting(local).size() : -1;
}

bool NasCopy::behind(const QString &local, const QDateTime &now) const
{
    if (!visible())
        return false;
    const QStringList files = waiting(local);
    for (const QString &file : files)
        if (QFileInfo(file).lastModified().secsTo(now) > 7200)
            return true;
    return false;
}
