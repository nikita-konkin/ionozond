#ifndef COUNTDOWN_H
#define COUNTDOWN_H

#include <QDateTime>
#include <QString>

/** The time left until a moment, written the way the panel shows it:
 * minutes and seconds, with hours in front once there are any, and zero once
 * the moment has passed. */
class Countdown final
{
public:
    Countdown(const QDateTime &now, const QDateTime &moment);
    QString text() const;

private:
    QDateTime m_now;
    QDateTime m_moment;
};

#endif
