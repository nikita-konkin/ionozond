#ifndef JOURNALLINE_H
#define JOURNALLINE_H

#include <QByteArray>
#include <QDateTime>
#include <QString>

/** One entry of `journalctl -o json`: the line the unit wrote, the cursor a
 * reopened follower resumes after so nothing is lost or shown twice, and
 * when journald received it. An entry written before the console first
 * opened the journal is a replay: worth showing in the log pane, never the
 * sounder's present state. Without a timestamp nobody can tell, so it counts
 * as a replay. */
class JournalLine final
{
public:
    explicit JournalLine(const QByteArray &json);
    QString message() const;
    QString cursor() const;
    bool replayed(const QDateTime &opened) const;

private:
    QString m_message;
    QString m_cursor;
    QDateTime m_time;
};

#endif
