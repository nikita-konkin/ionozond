#include "buildid.h"

#include <QFile>
#include <QRegularExpression>

BuildId::BuildId(const QString &path)
    : m_path(path)
{
}

QString BuildId::text() const
{
    QFile file(m_path);
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
        return QString::fromUtf8("—");
    const QString line = QString::fromUtf8(file.readLine()).trimmed();
    const QRegularExpressionMatch match = QRegularExpression(
        QLatin1String("^(\\S+) on ([^,]+), ([^,]+)")).match(line);
    if (!match.hasMatch())
        return line.isEmpty() ? QString::fromUtf8("—") : line;
    return match.captured(1) + QString::fromUtf8(" · ") + match.captured(2)
           + (match.captured(3) == QLatin1String("clean") ? QString() : QString::fromUtf8(" · изменён"));
}
