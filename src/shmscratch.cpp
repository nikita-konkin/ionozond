#include "shmscratch.h"

#include <QDir>
#include <QRegularExpression>
#include <QStorageInfo>

ShmScratch::ShmScratch(const QString &path)
    : m_path(path)
{
}

int ShmScratch::percent() const
{
    const QStorageInfo storage(m_path);
    if (!storage.isValid() || storage.bytesTotal() <= 0)
        return -1;
    return int(100 * (storage.bytesTotal() - storage.bytesAvailable()) / storage.bytesTotal());
}

int ShmScratch::stale() const
{
    const QRegularExpression name(QLatin1String("^hackrf-(\\d+)\\.(cs8|log)$"));
    int count = 0;
    const QStringList files = QDir(m_path).entryList(QDir::Files);
    for (const QString &file : files) {
        const QRegularExpressionMatch match = name.match(file);
        if (match.hasMatch() && !QDir(QLatin1String("/proc/") + match.captured(1)).exists())
            ++count;
    }
    return count;
}
