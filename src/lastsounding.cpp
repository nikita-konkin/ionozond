#include "lastsounding.h"
#include "lfpfile.h"

#include <QDir>
#include <QFileInfo>
#include <cmath>

LastSounding::LastSounding(const QString &stem)
    : m_stem(stem)
{
}

QString LastSounding::station() const
{
    const QString name = QFileInfo(m_stem).fileName();
    return name.left(name.size() - 16);
}

QDateTime LastSounding::start() const
{
    QDateTime moment = QDateTime::fromString(QFileInfo(m_stem).fileName().right(15), QLatin1String("yyyyMMdd_HHmmss"));
    moment.setTimeSpec(Qt::UTC);
    return moment;
}

QString LastSounding::detail() const
{
    LfpProducts products;
    if (!readLfp(m_stem + QLatin1String(".lfp"), products))
        return QString::fromUtf8("МПЧ — · .h5\u00a0—");
    const QString muf = products.mufMHz > 0.0f
                            ? QString::fromUtf8("МПЧ %1\u00a0МГц").arg(double(products.mufMHz), 0, 'f', 1)
                            : QString::fromUtf8("МПЧ —");
    const QDir day = QFileInfo(m_stem).dir();
    const QFileInfoList archives = day.entryInfoList(
        QStringList() << QString(QLatin1String("lfm_ionogram-%1-%2-*.h5")).arg(products.txName, products.rxName),
        QDir::Files);
    for (const QFileInfo &archive : archives) {
        const double epoch = archive.completeBaseName().section(QLatin1Char('-'), -1).toDouble();
        if (std::fabs(epoch - double(products.startEpochMs) / 1000.0) < 0.5)
            return muf + QString::fromUtf8(" · .h5\u00a0%1\u00a0МБ").arg(double(archive.size()) / 1048576.0, 0, 'f', 1);
    }
    return muf + QString::fromUtf8(" · .h5\u00a0—");
}

QString LastSounding::band() const
{
    LfpProducts products;
    if (!readLfp(m_stem + QLatin1String(".lfp"), products) || products.freqMaxMHz <= products.freqMinMHz)
        return QString();
    return QString::fromUtf8("%1–%2 МГц")
        .arg(double(products.freqMinMHz), 0, 'f', 1)
        .arg(double(products.freqMaxMHz), 0, 'f', 1);
}
