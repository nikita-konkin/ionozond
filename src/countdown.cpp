#include "countdown.h"

Countdown::Countdown(const QDateTime &now, const QDateTime &moment)
    : m_now(now), m_moment(moment)
{
}

QString Countdown::text() const
{
    const qint64 left = qMax(Q_INT64_C(0), m_now.secsTo(m_moment));
    const QString tail = QString(QLatin1String("%1:%2"))
                             .arg(left / 60 % 60, 2, 10, QLatin1Char('0'))
                             .arg(left % 60, 2, 10, QLatin1Char('0'));
    return left >= 3600 ? QString::number(left / 3600) + QLatin1Char(':') + tail : tail;
}
