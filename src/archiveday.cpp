#include "archiveday.h"

#include <QDir>
#include <QFileInfo>
#include <QRegularExpression>

ArchiveDay::ArchiveDay(const QString &path, const QDateTime &now)
    : m_path(path), m_now(now)
{
}

QMap<QString, QChar> ArchiveDay::soundings() const
{
    const QRegularExpression name(QLatin1String("^(.+_\\d{8}_\\d{6})\\.(lfs|lfp|lfs\\.partial)$"));
    QMap<QString, QChar> found;
    if (m_path.isEmpty())
        return found;
    const QFileInfoList files = QDir(m_path).entryInfoList(QDir::Files);
    for (const QFileInfo &file : files) {
        const QRegularExpressionMatch match = name.match(file.fileName());
        if (!match.hasMatch())
            continue;
        const QString stem = QDir(m_path).filePath(match.captured(1));
        const QString kind = match.captured(2);
        const QChar now = kind == QLatin1String("lfp") ? QLatin1Char('d')
                          : kind == QLatin1String("lfs.partial") ? QLatin1Char('f')
                          : file.lastModified().secsTo(m_now) > 600 ? QLatin1Char('f')
                                                                    : QLatin1Char('r');
        const QChar before = found.value(stem, QLatin1Char('r'));
        found.insert(stem, before == QLatin1Char('d') || now == QLatin1Char('d') ? QLatin1Char('d')
                           : before == QLatin1Char('f') || now == QLatin1Char('f') ? QLatin1Char('f')
                                                                                   : QLatin1Char('r'));
    }
    return found;
}

int ArchiveDay::count() const
{
    return soundings().values().count(QLatin1Char('d'));
}

int ArchiveDay::failures() const
{
    return soundings().values().count(QLatin1Char('f'));
}

QString ArchiveDay::latest(const QString &station) const
{
    const QMap<QString, QChar> found = soundings();
    QString best;
    for (auto it = found.constBegin(); it != found.constEnd(); ++it) {
        const QString name = QFileInfo(it.key()).fileName();
        const bool own = station.isEmpty() || name.left(name.size() - 16) == station;
        if (own && it.value() != QLatin1Char('r') && (best.isEmpty() || name.right(15) > QFileInfo(best).fileName().right(15)))
            best = it.key();
    }
    return best;
}

bool ArchiveDay::failed(const QString &stem) const
{
    return soundings().value(stem) == QLatin1Char('f');
}

qint64 ArchiveDay::bytes() const
{
    qint64 sum = 0;
    const QFileInfoList files = QDir(m_path).entryInfoList(QDir::Files);
    for (const QFileInfo &file : files)
        sum += file.size();
    return sum;
}
