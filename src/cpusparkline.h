#ifndef CPUSPARKLINE_H
#define CPUSPARKLINE_H

#include <QVector>
#include <QWidget>

/** The CPU row of the right panel: one line of bars, a bar a second for the
 * last minute on a 0 to 100 % scale, with the latest load written beside
 * them. It draws only what it is given and reads nothing itself. */
class CpuSparkline final : public QWidget
{
    Q_OBJECT

public:
    explicit CpuSparkline(QWidget *parent = nullptr);
    void add(double load);
    QSize sizeHint() const override;

protected:
    void paintEvent(QPaintEvent *event) override;

private:
    QVector<double> m_history;
};

#endif
