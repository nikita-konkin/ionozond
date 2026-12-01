#include "cpusparkline.h"

#include <QPainter>

CpuSparkline::CpuSparkline(QWidget *parent)
    : QWidget(parent), m_history(60, -1.0)
{
    setMinimumHeight(18);
}

void CpuSparkline::add(double load)
{
    m_history.removeFirst();
    m_history.append(load);
    update();
}

QSize CpuSparkline::sizeHint() const
{
    return QSize(140, 18);
}

void CpuSparkline::paintEvent(QPaintEvent *event)
{
    Q_UNUSED(event);
    QPainter painter(this);
    const int label = fontMetrics().boundingRect(QLatin1String("100 %")).width() + 6;
    const QRectF area(0, 1, width() - label, height() - 2);
    const double step = area.width() / m_history.size();
    painter.setPen(QColor(70, 70, 70));
    painter.drawLine(QPointF(area.left(), area.bottom()), QPointF(area.right(), area.bottom()));
    for (int i = 0; i < m_history.size(); ++i) {
        const double load = m_history.at(i);
        if (load < 0.0)
            continue;
        const double tall = qMax(1.0, area.height() * load / 100.0);
        painter.fillRect(QRectF(area.left() + i * step, area.bottom() - tall, qMax(1.0, step - 1.0), tall),
                         load >= 90.0 ? QColor(255, 200, 0) : QColor(0, 200, 0));
    }
    painter.setPen(QColor(205, 205, 205));
    painter.drawText(QRect(width() - label, 0, label, height()), Qt::AlignRight | Qt::AlignVCenter,
                     m_history.last() < 0.0 ? QString::fromUtf8("—") : QString(QLatin1String("%1 %")).arg(qRound(m_history.last())));
}
