#include "journalline.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

namespace {

QString text(const QJsonValue &value)
{
    if (!value.isArray())
        return value.toString();
    QByteArray bytes;
    const QJsonArray array = value.toArray();
    for (const QJsonValue &byte : array)
        bytes.append(char(byte.toInt()));
    return QString::fromUtf8(bytes);
}

QDateTime received(const QJsonValue &value)
{
    bool ok = false;
    const qint64 micro = value.toString().toLongLong(&ok);
    return ok && micro > 0 ? QDateTime::fromMSecsSinceEpoch(micro / 1000, Qt::UTC) : QDateTime();
}

}

JournalLine::JournalLine(const QByteArray &json)
    : m_message(text(QJsonDocument::fromJson(json).object().value(QLatin1String("MESSAGE")))),
      m_cursor(QJsonDocument::fromJson(json).object().value(QLatin1String("__CURSOR")).toString()),
      m_time(received(QJsonDocument::fromJson(json).object().value(QLatin1String("__REALTIME_TIMESTAMP"))))
{
}

QString JournalLine::message() const
{
    return m_message;
}

QString JournalLine::cursor() const
{
    return m_cursor;
}

bool JournalLine::replayed(const QDateTime &opened) const
{
    return !m_time.isValid() || m_time < opened;
}
