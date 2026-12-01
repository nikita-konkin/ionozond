#include "logtail.h"

#include <QFile>

LogTail::LogTail(const QString &path, qint64 reach)
    : m_path(path), m_reach(reach), m_offset(-1)
{
}

QStringList LogTail::lines()
{
    QFile file(m_path);
    if (!file.open(QIODevice::ReadOnly))
        return QStringList();
    if (m_offset > file.size())
        m_offset = 0;
    if (m_offset < 0) {
        const qint64 from = qMax(Q_INT64_C(0), file.size() - m_reach - 1);
        file.seek(from);
        const QByteArray lead = file.read(file.size() - from);
        m_offset = from == 0 ? 0 : from + lead.indexOf('\n') + 1;
    }
    file.seek(m_offset);
    const QByteArray chunk = file.readAll();
    const int end = chunk.lastIndexOf('\n');
    if (end < 0)
        return QStringList();
    m_offset += end + 1;
    return QString::fromUtf8(chunk.left(end)).split(QLatin1Char('\n'));
}
