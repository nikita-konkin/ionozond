#include "parametersdialog.h"

#include <cmath>
#include "ui_parametersdialog.h"

#include "common.h"
#include "radioaddress.h"

#include <QFileDialog>
#include <QFileInfo>
#include <QMessageBox>

ParametersDialog::ParametersDialog(QSettings *settings, QWidget *parent, bool serviceManaged)
    : QDialog(parent),
      ui(new Ui::ParametersDialog),
      m_settings(settings),
      m_serviceManaged(serviceManaged)
{
    ui->setupUi(this);

    /* The filter and NTP fields follow their enabling checkboxes, exactly as
     * the original wires them up ("1setEnabled(bool)" <- "2toggled(bool)"). */
    connect(ui->chbFilter, SIGNAL(toggled(bool)), ui->edtFilterLen, SLOT(setEnabled(bool)));
    connect(ui->chbFilter, SIGNAL(toggled(bool)), ui->edtFilterPointsCount, SLOT(setEnabled(bool)));
    connect(ui->chbFilter, SIGNAL(toggled(bool)), ui->lblFilterLen, SLOT(setEnabled(bool)));
    connect(ui->chbFilter, SIGNAL(toggled(bool)), ui->lblFilterPointsCount, SLOT(setEnabled(bool)));

    connect(ui->spbObjSizeH, SIGNAL(valueChanged(int)), this, SLOT(UpdateObjLevelHint()));
    connect(ui->spbObjSizeV, SIGNAL(valueChanged(int)), this, SLOT(UpdateObjLevelHint()));
    connect(ui->spbObjLevel, SIGNAL(valueChanged(double)), this, SLOT(UpdateObjLevelHint()));

    connect(ui->chbH5Archive, SIGNAL(toggled(bool)), this, SLOT(UpdateFormatsHint()));
    connect(ui->chbH5Archive, SIGNAL(toggled(bool)), ui->chbSaveRawVoltage, SLOT(setEnabled(bool)));
    connect(ui->chbSaveRawVoltage, SIGNAL(toggled(bool)), this, SLOT(UpdateFormatsHint()));
    connect(ui->chbKeepLfs, SIGNAL(toggled(bool)), this, SLOT(UpdateFormatsHint()));
    connect(ui->spbKeepLfsHours, SIGNAL(valueChanged(int)), this, SLOT(UpdateFormatsHint()));
    /* The window only means anything when something is being kept. */
    connect(ui->chbKeepLfs, SIGNAL(toggled(bool)), ui->spbKeepLfsHours, SLOT(setEnabled(bool)));
    connect(ui->chbKeepLfs, SIGNAL(toggled(bool)), ui->lblKeepLfsHours, SLOT(setEnabled(bool)));

    connect(ui->chbDirectSignalCutting, SIGNAL(toggled(bool)),
            ui->edtLfsrPolynomeDegree, SLOT(setEnabled(bool)));
    connect(ui->chbDirectSignalCutting, SIGNAL(toggled(bool)),
            ui->edtImpulseLength, SLOT(setEnabled(bool)));

    ReadSettings();
    if (m_serviceManaged) {
        ui->edtSoundApp->setEnabled(false);
        ui->btnSoundApp->setEnabled(false);
        ui->edtPyConfig->setReadOnly(true);
        ui->btnPyConfig->setEnabled(false);
        ui->lblReceiver->hide();
        ui->cmbReceiver->hide();
        ui->lblRadioAddr->hide();
        ui->edtRadioAddr->hide();
    }
}

ParametersDialog::~ParametersDialog()
{
    delete ui;
}

void ParametersDialog::SetParamsToComboBox(QComboBox *box, const QStringList &items,
                                           const int &index)
{
    box->clear();
    box->addItems(items);
    if (index >= 0 && index < items.size())
        box->setCurrentIndex(index);
}

void ParametersDialog::ReadSettings()
{
    if (!m_settings)
        return;

    ui->edtSoundApp->setText(m_settings->value(QLatin1String("sound_app")).toString());
    ui->edtPyConfig->setText(m_settings->value(QLatin1String("config_file")).toString());
    ui->edtIGDir->setText(m_settings->value(QLatin1String("data_dir")).toString());

    SetParamsToComboBox(ui->cmbSampleRate, SAMPLE_RATE_LIST(),
                        m_settings->value(QLatin1String("sample_rate_index")).toInt());
    SetParamsToComboBox(ui->cmbFftCount, FFT_COUNT_LIST(),
                        m_settings->value(QLatin1String("fft_count_index")).toInt());
    ui->edtRadioAddr->setText(m_settings->value(QLatin1String("radio_addr")).toString());
    ui->cmbReceiver->setCurrentIndex(
        m_settings->value(QLatin1String("receiver_backend"),
                          ui->cmbReceiver->count() - 1).toInt());
    SetParamsToComboBox(ui->cmbIgVerticalScale, IG_VERTICAL_SCALE_LIST(),
                        m_settings->value(QLatin1String("ig_vertical_scale_index")).toInt());

    ui->edtDec->setText(m_settings->value(QLatin1String("dec")).toString());

    const bool whiten = m_settings->value(QLatin1String("whiten")).toBool();
    ui->chbFilter->setChecked(whiten);
    ui->edtFilterLen->setText(m_settings->value(QLatin1String("whiten_len")).toString());
    ui->edtFilterPointsCount->setText(m_settings->value(QLatin1String("whiten_n")).toString());
    ui->edtFilterLen->setEnabled(whiten);
    ui->edtFilterPointsCount->setEnabled(whiten);
    ui->lblFilterLen->setEnabled(whiten);
    ui->lblFilterPointsCount->setEnabled(whiten);

    /*
     * Speckle filter. Hard-coded in the original at 9 x 3 / 11; exposed here
     * because it is the one control that trades a faint trace against a clean
     * background, and the right value depends on the path and the local
     * interference. The hint under it spells out the window total, since a
     * threshold only means anything relative to that.
     */
    ui->spbObjSizeH->setValue(
        m_settings->value(QLatin1String("obj_size_horizontal"), 9).toInt());
    ui->spbObjSizeV->setValue(
        m_settings->value(QLatin1String("obj_size_vertical"), 3).toInt());
    ui->spbObjLevel->setValue(
        m_settings->value(QLatin1String("obj_level"), 11.0).toDouble());
    UpdateObjLevelHint();

    /*
     * How finely the picture is drawn. Picture only: python/lfp_products.py
     * keeps LUF, MUF, SNR, PDP and the archive on the analysis grid. The
     * defaults match its IONO_PAD_DEFAULT / IONO_OVERLAP_DEFAULT, which is
     * what the sounder uses until this dialog has been saved once.
     */
    const int pads[] = { 1, 2, 4, 8 };
    for (int i = 0; i < 4; ++i)
        ui->cmbIonoPad->addItem(pads[i] == 1
            ? QString::fromUtf8("×1 (как в оригинале)")
            : QString::fromUtf8("×%1").arg(pads[i]), pads[i]);
    const int overlaps[] = { 1, 2, 4 };
    for (int i = 0; i < 3; ++i)
        ui->cmbIonoOverlap->addItem(QString::fromUtf8("×%1").arg(overlaps[i]),
                                    overlaps[i]);
    const int pad = ui->cmbIonoPad->findData(
        m_settings->value(QLatin1String("iono_pad"), 4).toInt());
    ui->cmbIonoPad->setCurrentIndex(pad >= 0 ? pad : 2);
    const int overlap = ui->cmbIonoOverlap->findData(
        m_settings->value(QLatin1String("iono_overlap"), 2).toInt());
    ui->cmbIonoOverlap->setCurrentIndex(overlap >= 0 ? overlap : 1);

    /* The console's own; it reaches chirp_config.py but the sounder ignores it. */
    ui->chbLiveIonogram->setChecked(
        m_settings->value(QLatin1String("live_ionogram"), true).toBool());

    /*
     * What each sounding leaves on disk. The .lfp sidecar is not offered as a
     * choice: it is the only thing the console itself opens, so a station that
     * stopped writing it would display nothing.
     *
     * The defaults are the chirpsounder2 archive on and the raw capture off,
     * which is what makes an unattended station sustainable -- 1.3 MB against
     * 80 MB, and the archive is the one of the two that another program can
     * read without our code.
     */
    ui->chbH5Archive->setChecked(
        m_settings->value(QLatin1String("h5_archive"), true).toBool());
    ui->chbSaveRawVoltage->setChecked(
        m_settings->value(QLatin1String("save_raw_voltage"), false).toBool());
    ui->chbSaveRawVoltage->setEnabled(ui->chbH5Archive->isChecked());
    const bool keepLfs = m_settings->value(QLatin1String("keep_lfs"), false).toBool();
    ui->chbKeepLfs->setChecked(keepLfs);
    ui->spbKeepLfsHours->setValue(
        m_settings->value(QLatin1String("keep_lfs_hours"), 0).toInt());
    ui->spbKeepLfsHours->setEnabled(keepLfs);
    ui->lblKeepLfsHours->setEnabled(keepLfs);

    /*
     * Where the NAS sync puts things, and how long the local copy stays.
     *
     * Here rather than in /etc/default/ionozond because this is the operator's
     * setting, not the host's: it needs no root, and it is where everything
     * else about this station is already changed. ionozond-nas.service reads
     * it out of chirp_config.py, and falls back to NAS_DEST in the defaults
     * file only for a host with no console.
     */
    ui->edtNasDir->setText(
        m_settings->value(QLatin1String("nas_dest")).toString());
    ui->spbNasKeepH5->setValue(
        m_settings->value(QLatin1String("nas_keep_h5_days"), -1).toInt());
    UpdateFormatsHint();

    /* Colour map combo: one entry per recovered map, index carried in UserRole. */
    ui->cmbIgColormap->clear();
    for (int i = 0; i < 10; ++i) {
        ui->cmbIgColormap->addItem(QString::number(i));
        ui->cmbIgColormap->setItemData(i, i, Qt::UserRole);
    }
    ui->cmbIgColormap->setCurrentIndex(
        m_settings->value(QLatin1String("ig_colormap_index")).toInt());

    ui->chbColorGradient->setChecked(
        m_settings->value(QLatin1String("colormap_gradient")).toBool());

    const bool cutting = m_settings->value(QLatin1String("direct_signal_cutting")).toBool();
    ui->chbDirectSignalCutting->setChecked(cutting);
    ui->edtLfsrPolynomeDegree->setText(
        m_settings->value(QLatin1String("lfsr_polynome_degree")).toString());
    /* DSCHIRP_FIX_EMPTY_TB: an absent or empty "tb" is written back verbatim on
     * OK, and the config writer then emits "tb = " -- a Python syntax error, so
     * the generated chirp_config.py cannot be imported by the sounder at all.
     * Real deployments carried tb = 0; default to that rather than faithfully
     * reproducing a file nothing can read. See docs/reverse-engineering.md. */
    QString impulseLength = m_settings->value(QLatin1String("tb")).toString();
    if (impulseLength.isEmpty())
        impulseLength = QLatin1String("0");
    ui->edtImpulseLength->setText(impulseLength);
    ui->edtLfsrPolynomeDegree->setEnabled(cutting);
    ui->edtImpulseLength->setEnabled(cutting);

    ui->cmbIgListCount->clear();
    for (int i = 1; i <= 6; ++i)
        ui->cmbIgListCount->addItem(QString::number(i));
    const int listCount = m_settings->value(QLatin1String("ig_list_count")).toInt();
    if (listCount >= 1 && listCount <= 6)
        ui->cmbIgListCount->setCurrentIndex(listCount - 1);

    ui->edtNtpServerName->setText(QLatin1String("ns1.volgatech.net"));

    m_settings->beginGroup(QLatin1String("Variations"));
    ui->spbSnrVarPeriod->setValue(m_settings->value(QLatin1String("snr_period_hour")).toInt());
    ui->spbSnrVarTimeBand->setValue(m_settings->value(QLatin1String("snr_time_band_min")).toInt());
    ui->spbSnrVarFreqBand->setValue(m_settings->value(QLatin1String("snr_freq_band_kHz")).toInt());
    ui->chbSnrAutoMax->setChecked(m_settings->value(QLatin1String("snr_automax")).toBool());
    ui->spbPdpVarPeriod->setValue(m_settings->value(QLatin1String("pdp_period_hour")).toInt());
    ui->spbPdpVarTimeBand->setValue(m_settings->value(QLatin1String("pdp_time_band_min")).toInt());
    ui->chbPdpAutoMax->setChecked(m_settings->value(QLatin1String("pdp_automax")).toBool());
    m_settings->endGroup();
}

void ParametersDialog::WriteSettings()
{
    if (!m_settings)
        return;

    m_settings->setValue(QLatin1String("sound_app"), ui->edtSoundApp->text());
    m_settings->setValue(QLatin1String("config_file"), ui->edtPyConfig->text());
    m_settings->setValue(QLatin1String("data_dir"), ui->edtIGDir->text());

    m_settings->setValue(QLatin1String("sample_rate_index"), ui->cmbSampleRate->currentIndex());
    m_settings->setValue(QLatin1String("sample_rate"), ui->cmbSampleRate->currentText());
    m_settings->setValue(QLatin1String("fft_count_index"), ui->cmbFftCount->currentIndex());
    m_settings->setValue(QLatin1String("radio_addr"), ui->edtRadioAddr->text().trimmed());
    m_settings->setValue(QLatin1String("receiver_backend"),
                         ui->cmbReceiver->currentIndex());
    m_settings->setValue(QLatin1String("ig_vertical_scale_index"),
                         ui->cmbIgVerticalScale->currentIndex());
    m_settings->setValue(QLatin1String("dec"), ui->edtDec->text());
    m_settings->setValue(QLatin1String("if_rate"), QLatin1String("sample_rate/dec"));

    m_settings->setValue(QLatin1String("whiten"), ui->chbFilter->isChecked());
    m_settings->setValue(QLatin1String("whiten_len"), ui->edtFilterLen->text());
    m_settings->setValue(QLatin1String("whiten_n"), ui->edtFilterPointsCount->text());

    m_settings->setValue(QLatin1String("obj_size_horizontal"), ui->spbObjSizeH->value());
    m_settings->setValue(QLatin1String("obj_size_vertical"), ui->spbObjSizeV->value());
    m_settings->setValue(QLatin1String("obj_level"), ui->spbObjLevel->value());
    m_settings->setValue(QLatin1String("iono_pad"), ui->cmbIonoPad->currentData().toInt());
    m_settings->setValue(QLatin1String("iono_overlap"),
                         ui->cmbIonoOverlap->currentData().toInt());
    m_settings->setValue(QLatin1String("live_ionogram"), ui->chbLiveIonogram->isChecked());

    m_settings->setValue(QLatin1String("h5_archive"), ui->chbH5Archive->isChecked());
    m_settings->setValue(QLatin1String("save_raw_voltage"), ui->chbSaveRawVoltage->isChecked());
    m_settings->setValue(QLatin1String("keep_lfs"), ui->chbKeepLfs->isChecked());
    m_settings->setValue(QLatin1String("keep_lfs_hours"), ui->spbKeepLfsHours->value());

    /* Trailing separators are stripped: rsync treats "dir" and "dir/"
     * differently for the source, and a stored value that sometimes has one
     * is a difference nobody will think to look for. */
    QString nasDir = ui->edtNasDir->text().trimmed();
    while (nasDir.size() > 1 && nasDir.endsWith(QLatin1Char('/')))
        nasDir.chop(1);
    m_settings->setValue(QLatin1String("nas_dest"), nasDir);
    m_settings->setValue(QLatin1String("nas_keep_h5_days"), ui->spbNasKeepH5->value());

    m_settings->setValue(QLatin1String("ig_colormap_index"), ui->cmbIgColormap->currentIndex());
    m_settings->setValue(QLatin1String("colormap_gradient"), ui->chbColorGradient->isChecked());

    m_settings->setValue(QLatin1String("direct_signal_cutting"),
                         ui->chbDirectSignalCutting->isChecked());
    m_settings->setValue(QLatin1String("lfsr_polynome_degree"),
                         ui->edtLfsrPolynomeDegree->text());
    m_settings->setValue(QLatin1String("tb"), ui->edtImpulseLength->text());
    m_settings->setValue(QLatin1String("ig_list_count"),
                         ui->cmbIgListCount->currentText());

    m_settings->beginGroup(QLatin1String("Variations"));
    m_settings->setValue(QLatin1String("snr_period_hour"), ui->spbSnrVarPeriod->value());
    m_settings->setValue(QLatin1String("snr_time_band_min"), ui->spbSnrVarTimeBand->value());
    m_settings->setValue(QLatin1String("snr_freq_band_kHz"), ui->spbSnrVarFreqBand->value());
    m_settings->setValue(QLatin1String("snr_automax"), ui->chbSnrAutoMax->isChecked());
    m_settings->setValue(QLatin1String("pdp_period_hour"), ui->spbPdpVarPeriod->value());
    m_settings->setValue(QLatin1String("pdp_time_band_min"), ui->spbPdpVarTimeBand->value());
    m_settings->setValue(QLatin1String("pdp_automax"), ui->chbPdpAutoMax->isChecked());
    m_settings->endGroup();

    m_settings->sync();
}

/*
 * What the chosen formats cost per day, and what they give up.
 *
 * Rates are per sounding at the standard 300 s repetition -- 288 a day --
 * measured on this station: 80 MB of capture, 1.3 MB of archive, 60 kB of
 * sidecar. Stated as GB/day rather than per file because the number that
 * decides the setting is the one the disk sees.
 */
void ParametersDialog::UpdateFormatsHint()
{
    const bool h5 = ui->chbH5Archive->isChecked();
    const bool raw = h5 && ui->chbSaveRawVoltage->isChecked();
    const bool lfs = ui->chbKeepLfs->isChecked();
    const int hours = ui->spbKeepLfsHours->value();

    /*
     * Two numbers, because they answer different questions. The daily rate
     * says whether the station is sustainable at all; the standing total says
     * whether it fits on this disk -- and with a retention window those are
     * not the same number.
     */
    const double perDay = 288.0;
    double gb = perDay * 0.06e-3;                 /* the sidecars alone */
    /* The power spectrogram is 1.25 MB; beside it goes either the echo
     * window, 1.57 MB, or the full voltage, 69 MB. */
    const double h5MB = raw ? 70.3 : 2.8;
    if (h5)  gb += perDay * h5MB * 1e-3;
    if (lfs) gb += perDay * 80.0e-3;

    QString text = tr("около %1 ГБ в сутки при периоде 300 с").arg(gb, 0, 'f', 1);
    QString colour = QLatin1String("#808080");

    if (!h5 && !lfs) {
        /* Neither survives the day, so nothing can ever be recomputed: the
         * sidecar holds the gated dB array and nothing else. This is a
         * legitimate choice for a display-only station and a trap for any
         * other, so it is said plainly rather than left to be discovered. */
        text += tr("  --  повторная обработка станет невозможна: "
                   "останется только .lfp");
        colour = QLatin1String("#c04040");
    } else if (!h5) {
        text += tr("  --  без архива записи не удаляются автоматически");
    } else if (!lfs) {
        text += tr("  --  запись удаляется после проверки архива");
    } else if (hours > 0) {
        /* What the window actually occupies, which is the number that decides
         * whether the setting is possible on this disk. */
        const double standing = hours * (perDay / 24.0) * 80.0e-3;
        text = tr("около %1 ГБ записей в хранении (%2 ч) плюс %3 ГБ архива в сутки")
                   .arg(standing, 0, 'f', 1).arg(hours)
                   .arg(perDay * h5MB * 1e-3, 0, 'f', 2);
    } else {
        text += tr("  --  записи не удаляются");
    }

    ui->lblFormatsHint->setStyleSheet(
        QLatin1String("color: ") + colour + QLatin1Char(';'));
    ui->lblFormatsHint->setText(text);
}

void ParametersDialog::UpdateObjLevelHint()
{
    const int w = ui->spbObjSizeH->value();
    const int h = ui->spbObjSizeV->value();
    const int window = w * h;
    const double level = ui->spbObjLevel->value();
    ui->spbObjLevel->setMaximum(window);

    /*
     * The useful thing to say is not what fraction of the window the threshold
     * is, but how thick a trace has to be to meet it.
     *
     * The filter counts surviving neighbours, so a trace occupying k delay rows
     * inside the window contributes at most w*k. Counts on a clean trace are
     * therefore quantised to multiples of w -- measured 9, 18 for a 9x3 window
     * at one, two and three rows -- and the threshold has cliffs there rather
     * than a gradient. Anything above w deletes a one-row-thick trace outright
     * however strong it is, and above w*h nothing can survive at all.
     */
    const int needRows = (w > 0) ? (int)std::ceil(level / w) : 0;

    QString text;
    QString colour = QLatin1String("#808080");

    if (needRows > h) {
        text = tr("невозможно: нужен след толще окна (%1 строк)").arg(h);
        colour = QLatin1String("#c04040");
    } else {
        text = tr("след должен быть не тоньше %1 из %2 строк").arg(needRows).arg(h);
        if (needRows >= h) {
            /* The trace has to fill the window's whole height: only the
             * thickest part of a strong trace will, and everything else goes. */
            text += tr("  --  жёстко, останется только ядро следа");
            colour = QLatin1String("#c04040");
        } else if (needRows <= 1) {
            text += tr("  --  мягко: фон останется шумным");
        }
    }

    ui->lblObjLevelHint->setText(text);
    ui->lblObjLevelHint->setStyleSheet(QLatin1String("color: ") + colour + QLatin1Char(';'));
}


void ParametersDialog::on_btbOkCancel_accepted()
{
    /*
     * The original validates that the configured paths exist and refuses to
     * accept otherwise, showing "<file> не существует". Reproduced, because
     * driving the original showed it is what blocks a session from starting.
     */
    const QString radioAddress = ui->edtRadioAddr->text().trimmed();
    if (!m_serviceManaged && !RadioAddress().isValid(radioAddress)) {
        QMessageBox::critical(this, tr("Parameters"), tr("Invalid USRP address"));
        return;
    }

    const QString soundApp = ui->edtSoundApp->text();
    const QString config   = ui->edtPyConfig->text();
    const QString igDir    = ui->edtIGDir->text();

    struct { QString path; bool isDir; } checks[] = {
        { soundApp, false }, { config, false }, { igDir, true }
    };

    for (const auto &check : checks) {
        if (m_serviceManaged && !check.isDir)
            continue;
        const QFileInfo info(check.path);
        const bool ok = check.isDir ? info.isDir() : info.isFile();
        if (!ok) {
            QMessageBox::critical(
                this, QString::fromUtf8("Параметры"),
                QString::fromUtf8("<b>%1</b> не существует").arg(check.path));
            return;
        }
    }

    WriteSettings();

    emit changeSoundAppFileName(soundApp);
    emit changeConfigFileName(config);
    emit igDirChanged(igDir);

    accept();
}

void ParametersDialog::on_btbOkCancel_rejected()
{
    reject();
}

void ParametersDialog::on_btnSoundApp_clicked()
{
    const QString f = QFileDialog::getOpenFileName(
        this, QString::fromUtf8("Программа зондирования"), ui->edtSoundApp->text());
    if (!f.isEmpty())
        ui->edtSoundApp->setText(f);
}

void ParametersDialog::on_btnPyConfig_clicked()
{
    const QString f = QFileDialog::getOpenFileName(
        this, QString::fromUtf8("Конфигурация"), ui->edtPyConfig->text());
    if (!f.isEmpty())
        ui->edtPyConfig->setText(f);
}

void ParametersDialog::on_btnNasDir_clicked()
{
    /* Starts at /mnt rather than at the home directory: the destination is a
     * mounted share, and every one on this station lives there. */
    QString start = ui->edtNasDir->text();
    if (start.isEmpty())
        start = QLatin1String("/mnt");
    const QString d = QFileDialog::getExistingDirectory(
        this, QString::fromUtf8("Каталог на NAS"), start);
    if (!d.isEmpty())
        ui->edtNasDir->setText(d);
}

void ParametersDialog::on_btnIGDir_clicked()
{
    const QString d = QFileDialog::getExistingDirectory(
        this, QString::fromUtf8("Каталог для ионограмм"), ui->edtIGDir->text());
    if (!d.isEmpty())
        ui->edtIGDir->setText(d);
}
