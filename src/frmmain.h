#ifndef FRMMAIN_H
#define FRMMAIN_H

#include "common.h"
#include "cpuload.h"
#include "logtail.h"
#include "qigframe.h"
#include "sounderinstance.h"
#include "sounderreport.h"
#include "stationunits.h"

#include <QDateTime>
#include <QHash>
#include <QList>
#include <QSet>
#include <QMainWindow>
#include <QProcess>
#include <QSettings>

namespace Ui { class frmMain; }

/*
 * Main window.
 *
 * Slot and signal names come from the moc string table of the original:
 *   ReadConsole, ReadConsoleError, ParamsDlgClose, ScheduleDlgClose,
 *   on_btnStartStop_clicked, on_btnParams_clicked, on_btnSchedule_clicked,
 *   setSoundAppFileName(fileName), setConfigFileName(fileName),
 *   setRx(rxName), getRxName, onIgDirNameChanged(dir),
 *   SetCurrentDateTime(dateTime)
 */
class frmMain : public QMainWindow
{
    Q_OBJECT

public:
    explicit frmMain(const SounderInstance &instance, QWidget *parent = 0);
    ~frmMain();

protected:
    /* Stops the sounder before the window goes. Without this Qt destroys the
     * QProcess while the child is still running, which orphans a sounding that
     * then keeps the radio and writes captures nobody is watching. */
    virtual void closeEvent(QCloseEvent *event);

    QString getSoundAppFileName() const;
    QString getConfigFileName() const;
    QString getRxName() const;
    QString getIgDirName() const;

    QBaseSoundParams getBaseSoundParams() const;
    QRxParams        getRxParams();
    SnrVarParams     getSnrVarParams();
    PdpVarParams     getPdpVarParams();
    QString          getRxNameFromSchedule();

public slots:
    void setSoundAppFileName(const QString &fileName);
    void setConfigFileName(const QString &fileName);
    void setRx(const QString &rxName);
    void onIgDirNameChanged(const QString &dir);
    void SetCurrentDateTime(const QDateTime &dateTime);

    void ReadConsole();
    void ReadConsoleError();
    /* Pick up captures that appear while the console is running. */
    void ScanForNewCaptures();
    /* Draw the sounding being recorded, column by column, as it arrives. */
    void UpdateLiveCaptures();
    void ParamsDlgClose();
    void ScheduleDlgClose();

private slots:
    void RefreshStation();
    void onStationHeightChanged(const QString &name, int height);
    void on_btnStartStop_clicked();
    void on_btnParams_clicked();
    void on_btnSchedule_clicked();
    void ReadUnits();
    void ReadUnitFiles();
    void ReadUnitShow();
    /* The sounder unit and the site's agents, polled with one systemctl
     * show; the START button follows what it says. */
    void ProbeSounderUnit();
    void ReadSounderUnit();
    void ReadControl();
    void StartJournal();
    void JournalStopped();
    void ReadJournal();
    void ReadJournalError();
    void RequestSite();
    void ReadSite();

private:
    void seanseStart();
    void seanseStop();
    /* What START and STOP do once the selected sounder unit is installed:
     * ask systemd, through polkit, without waiting on the GUI thread. */
    void serviceStart();
    void serviceStop();
    /* The checks and chirp_config.py every START needs, whoever runs the
     * sounder. False when the operator cancelled or the file failed. */
    bool prepareStart();
    QString receiverName() const;
    /* One line of the sounder's output, from its stdout or its journal:
     * a STATUS line for the panel, anything else for the log pane. */
    void takeSounderLine(const QString &line);
    void ShowSounderState();
    void RefreshRemote();
    bool CreateConfigFile();
    /* Write chirp_config.py and, if a sounder is running, say that it is
     * still using what it started with. */
    void ApplyConfigChange(const QString &what);
    void CreateActiveSchedule();
    /* Run the schedule and parameter checks (schedulecheck.h) and log what
     * they find. With `popupNew`, errors and warnings not logged before are
     * also shown in a message box. Returns the number of errors. */
    int  CheckSettings(bool popupNew);
    QStringList m_knownIssues;

    /* The sounder's own progress channel. Returns true when the line was a
     * STATUS line and has been consumed, so it never reaches the log pane. */
    bool handleStatusLine(const QString &line);
    class QSessionInfoWidget *sessionWidget(const QString &stationName) const;

    /* True while the sounder says it is recording. Heavy work is held off
     * until it is not -- see ScanForNewCaptures. */
    bool                   m_sounderCapturing;
    QSet<QString>          m_loadedCaptures;
    QHash<QString, qint64> m_growing;      /* path -> size at the last scan */
    class QTimer          *m_scanTimer;
    class QTimer          *m_liveTimer;
    /* The station panels, in a scroll area, each with its own height. */
    class StationStack    *m_stations;

    /* One QIGFrame per active transmitter, added to m_stations. */
    void CreateIgAreas();
    /* The session rows only -- rebuilt whenever the schedule changes. */
    void CreateSessionRows();
    /* Rebuild everything the schedule decides, after it has been edited. */
    void RebuildStations(const QString &reason = QString());
    /* Captures in one day directory as .lfs paths, found through either the
     * capture or its sidecar, so a pruned archive stays visible. */
    static QStringList CapturesIn(const class QDir &day, const QString &station);
    static bool CaptureSettled(const QString &lfsPath, QHash<QString, qint64> &growing);
    /* Still the sounder's: being recorded, or recorded and waiting for the
     * sounder to write its sidecar. Neither is loaded as a finished capture. */
    static bool AwaitingSounder(const QString &lfsPath);
    /* Session rows and the station status in the right-hand panel. */
    void CreateControlPanel();
    void RefreshClock(const QDateTime &now);
    /* Launch the three systemctl listings for the "Службы" section and, once
     * they have all finished, rebuild its rows. */
    void StartServices();
    void MaybeRefreshServices();
    void RefreshServices();
    QStringList watchedPatterns() const;

    QList<QSessionInfoWidget *> m_sessionWidgets;
    QList<QTxParams>            m_sessionParams;
    SounderReport               m_report;
    CpuLoad                     m_cpu;
    LogTail                     m_chirpLog;
    class QTimer               *m_stationTimer;
    bool                        m_serviceActive;
    QHash<QString, QString>     m_bands;
    /* Load the most recent capture on disk for each station, so the window
     * has something to show when opened on an archive. */
    void LoadLatestCaptures();

    QList<QIGFrame *> m_igFrames;

    /* Append a line to the console pane in the given colour, the way
     * seanseStart()/seanseStop() do for START and STOP. */
    void console(const QString &text, const QColor &colour);

    Ui::frmMain *ui;
    const SounderInstance m_instance;

    QSettings *m_settings;        // config.ini
    QSettings *m_scheduleSettings; // schedule.ini
    QProcess  *m_soundProcess;
    QProcess  *m_unitsProcess;
    QProcess  *m_unitFilesProcess;
    QProcess  *m_unitShowProcess;
    QString    m_unitsText;
    QString    m_unitFilesText;
    QString    m_showText;
    QProcess  *m_probeProcess;
    QProcess  *m_controlProcess;
    QProcess  *m_journalProcess;
    class QTimer *m_probeTimer;
    class QTimer *m_siteTimer;
    class QNetworkAccessManager *m_network;
    class QNetworkReply *m_siteReply;
    StationUnits m_units;
    bool       m_unitsKnown;
    bool       m_journalOpened;
    QByteArray m_journalRest;
    QString    m_journalCursor;
    QDateTime  m_journalSince;
    int        m_journalDelay;
    class QTimer *m_journalTimer;
    bool       m_probeAgain;
    bool       m_siteAgain;
    QString    m_sounderState;
    QString    m_controlVerb;
    QString    m_agentConfigPath;
    QString    m_agentStation;
    QString    m_agentTarget;
    qint64     m_siteAge;

    QString m_soundAppFileName;
    QString m_configFileName;
    QString m_rxName;
    bool    m_running;
};

#endif /* FRMMAIN_H */
