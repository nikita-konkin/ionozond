#ifndef LOGTAIL_H
#define LOGTAIL_H

#include <QString>
#include <QStringList>

/** The whole lines appended to a log since it was last read. The first read
 * reaches back at most `reach` bytes from the end, so a log grown over
 * months is never read whole; a log that shrank is read again from the
 * start. Used for the sounder's chirp.log, which the sounder writes even
 * when it runs as a service and its stdout never reaches the console. */
class LogTail final
{
public:
    LogTail(const QString &path, qint64 reach);
    QStringList lines();

private:
    QString m_path;
    qint64 m_reach;
    qint64 m_offset;
};

#endif
