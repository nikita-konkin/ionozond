#ifndef ARCHIVEDAY_H
#define ARCHIVEDAY_H

#include <QDateTime>
#include <QMap>
#include <QString>

/** One day directory of the archive, read as the soundings it holds. A
 * sounding is a capture stem, <station>_<yyyyMMdd>_<hhmmss>, with any of its
 * .lfs, its .lfp sidecar, or the .lfs.partial the sounder leaves when a
 * capture stops short. It is done once its sidecar exists, failed when it
 * left a .partial or when its .lfs has sat unchanged for ten minutes with no
 * sidecar beside it, and still the sounder's otherwise. */
class ArchiveDay final
{
public:
    ArchiveDay(const QString &path, const QDateTime &now);
    int count() const;
    int failures() const;
    QString latest(const QString &station) const;
    bool failed(const QString &stem) const;
    qint64 bytes() const;

private:
    QMap<QString, QChar> soundings() const;
    QString m_path;
    QDateTime m_now;
};

#endif
