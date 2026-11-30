#include "MLCrash.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDateTime>
#include <QtCore/QDir>
#include <QtCore/QDirIterator>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QLoggingCategory>
#include <QtCore/QMutex>
#include <QtCore/QStandardPaths>
#include <QtCore/QStringList>
#include <QtCore/QSysInfo>
#include <QtCore/QTimer>
#include <QtCore/QUrl>
#include <QtGui/QDesktopServices>

#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <exception>

#ifdef Q_OS_WIN
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <dbghelp.h>
#include <csignal>
#include <cwchar>
#else
#include <csignal>
#include <execinfo.h>
#include <fcntl.h>
#include <unistd.h>
#include <ctime>
#endif

#ifndef ML_GCS_VERSION
#define ML_GCS_VERSION "dev"
#endif

Q_LOGGING_CATEGORY(MLCrashLog, "MobilityLab.Crash")

namespace {

constexpr int kKeepSessions = 10;
constexpr int kKeepCrashes = 20;
constexpr qint64 kMaxLogBytes = 8 * 1024 * 1024;
constexpr int kRing = 60;

QString g_logDir;
QString g_sessionPath;
QString g_markerPath;
QString g_prevMarker;               // previous run's marker contents (read before ours is written)
QMutex g_mutex;
QFile *g_log = nullptr;
qint64 g_written = 0;
bool g_capped = false;
QStringList g_ring;
QtMessageHandler g_prevHandler = nullptr;
std::atomic<int> g_crashing{0};
MLCrash *g_instance = nullptr;
thread_local bool t_inHandler = false;

#ifdef Q_OS_WIN
wchar_t g_crashDirW[MAX_PATH] = {};
LPTOP_LEVEL_EXCEPTION_FILTER g_prevUef = nullptr;
#else
char g_crashDirA[1024] = {};
#endif

char typeChar(QtMsgType t)
{
    switch (t) {
    case QtDebugMsg: return 'D';
    case QtInfoMsg: return 'I';
    case QtWarningMsg: return 'W';
    case QtCriticalMsg: return 'E';
    case QtFatalMsg: return 'F';
    }
    return '?';
}

void messageHandler(QtMsgType type, const QMessageLogContext &ctx, const QString &msg)
{
    if (g_prevHandler) {
        g_prevHandler(type, ctx, msg);
    }
    if (t_inHandler) {
        return;
    }
    const char *cat = ctx.category ? ctx.category : "";
    const bool ours = std::strncmp(cat, "MobilityLab", 11) == 0 || std::strcmp(cat, "qml") == 0 || std::strcmp(cat, "js") == 0;
    const bool keep = type == QtWarningMsg || type == QtCriticalMsg || type == QtFatalMsg || (type == QtInfoMsg && ours);
    if (!keep) {
        return;
    }
    t_inHandler = true;
    const QString line = QStringLiteral("%1 %2 %3: %4\n")
                             .arg(QTime::currentTime().toString(QStringLiteral("HH:mm:ss.zzz")))
                             .arg(QLatin1Char(typeChar(type)))
                             .arg(QString::fromLatin1(cat), msg);
    {
        QMutexLocker lock(&g_mutex);
        g_ring.append(line);
        if (g_ring.size() > kRing) {
            g_ring.removeFirst();
        }
        if (g_log && !g_capped) {
            const QByteArray b = line.toUtf8();
            g_log->write(b);
            g_log->flush();            // a crash must not lose what was written just before it
            g_written += b.size();
            if (g_written > kMaxLogBytes) {
                g_log->write("… session log size limit reached; further lines are not written\n");
                g_log->flush();
                g_capped = true;
            }
        }
    }
    t_inHandler = false;
}

void prune(const QString &dir, const QString &pattern, int keep)
{
    QFileInfoList l = QDir(dir).entryInfoList(QStringList{pattern}, QDir::Files, QDir::Time);
    for (int i = keep; i < l.size(); i++) {
        QFile::remove(l[i].absoluteFilePath());
    }
}

#ifdef Q_OS_WIN
// ---- Windows crash writer: only Win32 calls, no Qt, no heap where avoidable -------------------------
void wPrint(HANDLE h, const char *fmt, ...)
{
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    const int n = _vsnprintf_s(buf, sizeof(buf), _TRUNCATE, fmt, ap);
    va_end(ap);
    DWORD w = 0;
    if (n > 0) {
        WriteFile(h, buf, static_cast<DWORD>(n), &w, nullptr);
    } else if (n < 0) {
        WriteFile(h, buf, static_cast<DWORD>(std::strlen(buf)), &w, nullptr);
    }
}

void moduleOf(DWORD64 addr, char *name, size_t cap, DWORD64 *base)
{
    name[0] = 0;
    *base = 0;
    HMODULE m = nullptr;
    if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           reinterpret_cast<LPCWSTR>(addr), &m) && m) {
        wchar_t wn[MAX_PATH] = {};
        GetModuleFileNameW(m, wn, MAX_PATH);
        const wchar_t *slash = wcsrchr(wn, L'\\');
        WideCharToMultiByte(CP_UTF8, 0, slash ? slash + 1 : wn, -1, name, static_cast<int>(cap), nullptr, nullptr);
        *base = reinterpret_cast<DWORD64>(m);
    }
}

void writeCrash(EXCEPTION_POINTERS *ep, const char *kind)
{
    SYSTEMTIME st;
    GetLocalTime(&st);
    wchar_t stem[MAX_PATH];
    _snwprintf_s(stem, _TRUNCATE, L"%s\\crash-%04d%02d%02d-%02d%02d%02d", g_crashDirW, st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond);
    wchar_t txt[MAX_PATH], dmp[MAX_PATH];
    _snwprintf_s(txt, _TRUNCATE, L"%s.txt", stem);
    _snwprintf_s(dmp, _TRUNCATE, L"%s.dmp", stem);

    HANDLE h = CreateFileW(txt, GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    CONTEXT ctx;
    if (ep && ep->ContextRecord) {
        ctx = *ep->ContextRecord;
    } else {
        RtlCaptureContext(&ctx);
    }
    if (h != INVALID_HANDLE_VALUE) {
        wPrint(h, "MobilityLab GCS %s crash record\r\n", ML_GCS_VERSION);
        wPrint(h, "time: %04d-%02d-%02d %02d:%02d:%02d\r\n", st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond);
        wPrint(h, "kind: %s\r\nthread: %lu\r\n", kind, GetCurrentThreadId());
        if (ep && ep->ExceptionRecord) {
            const EXCEPTION_RECORD *r = ep->ExceptionRecord;
            char mod[260];
            DWORD64 base = 0;
            moduleOf(reinterpret_cast<DWORD64>(r->ExceptionAddress), mod, sizeof(mod), &base);
            wPrint(h, "exception: 0x%08lX at %p (%s+0x%llX)\r\n", r->ExceptionCode, r->ExceptionAddress, mod,
                   static_cast<unsigned long long>(reinterpret_cast<DWORD64>(r->ExceptionAddress) - base));
            if (r->ExceptionCode == EXCEPTION_ACCESS_VIOLATION && r->NumberParameters >= 2) {
                wPrint(h, "access violation: %s address 0x%llX\r\n", r->ExceptionInformation[0] == 0 ? "read" : (r->ExceptionInformation[0] == 1 ? "write" : "execute"),
                       static_cast<unsigned long long>(r->ExceptionInformation[1]));
            }
        }
        // stack: module + offset of each frame (function names when symbols are available)
        HANDLE proc = GetCurrentProcess();
        SymSetOptions(SYMOPT_UNDNAME | SYMOPT_DEFERRED_LOADS | SYMOPT_FAIL_CRITICAL_ERRORS);
        const BOOL symOk = SymInitialize(proc, nullptr, TRUE);
        STACKFRAME64 sf = {};
#if defined(_M_X64)
        const DWORD machine = IMAGE_FILE_MACHINE_AMD64;
        sf.AddrPC.Offset = ctx.Rip;
        sf.AddrFrame.Offset = ctx.Rbp;
        sf.AddrStack.Offset = ctx.Rsp;
#elif defined(_M_ARM64)
        const DWORD machine = IMAGE_FILE_MACHINE_ARM64;
        sf.AddrPC.Offset = ctx.Pc;
        sf.AddrFrame.Offset = ctx.Fp;
        sf.AddrStack.Offset = ctx.Sp;
#else
        const DWORD machine = IMAGE_FILE_MACHINE_I386;
        sf.AddrPC.Offset = ctx.Eip;
        sf.AddrFrame.Offset = ctx.Ebp;
        sf.AddrStack.Offset = ctx.Esp;
#endif
        sf.AddrPC.Mode = sf.AddrFrame.Mode = sf.AddrStack.Mode = AddrModeFlat;
        wPrint(h, "stack:\r\n");
        alignas(SYMBOL_INFO) char symBuf[sizeof(SYMBOL_INFO) + 256];
        for (int i = 0; i < 48; i++) {
            if (!StackWalk64(machine, proc, GetCurrentThread(), &sf, &ctx, nullptr, SymFunctionTableAccess64, SymGetModuleBase64, nullptr)) {
                break;
            }
            if (sf.AddrPC.Offset == 0) {
                break;
            }
            char mod[260];
            DWORD64 base = 0;
            moduleOf(sf.AddrPC.Offset, mod, sizeof(mod), &base);
            const char *fn = "";
            DWORD64 disp = 0;
            if (symOk) {
                auto *si = reinterpret_cast<SYMBOL_INFO *>(symBuf);
                std::memset(symBuf, 0, sizeof(symBuf));
                si->SizeOfStruct = sizeof(SYMBOL_INFO);
                si->MaxNameLen = 255;
                if (SymFromAddr(proc, sf.AddrPC.Offset, &disp, si)) {
                    fn = si->Name;
                }
            }
            wPrint(h, "  #%02d %s+0x%llX %s%s\r\n", i, mod[0] ? mod : "?", static_cast<unsigned long long>(sf.AddrPC.Offset - base),
                   fn, fn[0] ? "" : "");
        }
        if (symOk) {
            SymCleanup(proc);
        }
        // last lines of the session log (skipped if the crashing thread holds the log lock)
        if (g_mutex.tryLock(200)) {
            wPrint(h, "last log lines:\r\n");
            for (const QString &l : std::as_const(g_ring)) {
                const QByteArray b = l.toUtf8();
                DWORD w = 0;
                WriteFile(h, b.constData(), static_cast<DWORD>(b.size()), &w, nullptr);
            }
            g_mutex.unlock();
        }
        CloseHandle(h);
    }
    HANDLE d = CreateFileW(dmp, GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (d != INVALID_HANDLE_VALUE) {
        MINIDUMP_EXCEPTION_INFORMATION mei = {};
        mei.ThreadId = GetCurrentThreadId();
        mei.ExceptionPointers = ep;
        mei.ClientPointers = FALSE;
        const MINIDUMP_TYPE t = static_cast<MINIDUMP_TYPE>(MiniDumpWithIndirectlyReferencedMemory | MiniDumpScanMemory | MiniDumpWithThreadInfo | MiniDumpWithUnloadedModules);
        MiniDumpWriteDump(GetCurrentProcess(), GetCurrentProcessId(), d, t, ep ? &mei : nullptr, nullptr, nullptr);
        CloseHandle(d);
    }
}

LONG WINAPI unhandledFilter(EXCEPTION_POINTERS *ep)
{
    if (g_crashing.exchange(1) == 0) {
        writeCrash(ep, "unhandled exception");
    }
    return g_prevUef ? g_prevUef(ep) : EXCEPTION_EXECUTE_HANDLER;
}

void abortHandler(int)
{
    if (g_crashing.exchange(1) == 0) {
        writeCrash(nullptr, "abort");
    }
}

void purecallHandler()
{
    if (g_crashing.exchange(1) == 0) {
        writeCrash(nullptr, "pure virtual call");
    }
    std::abort();
}
#else
// ---- Linux: signal handler, async-signal-safe calls only (plus backtrace) ------------------------------
void sPuts(int fd, const char *s) { ssize_t r = ::write(fd, s, std::strlen(s)); (void)r; }
void sNum(int fd, unsigned long long v, int base = 10)
{
    char b[32];
    int i = 31;
    b[i] = 0;
    if (v == 0) b[--i] = '0';
    while (v && i > 0) { const int d = static_cast<int>(v % base); b[--i] = static_cast<char>(d < 10 ? '0' + d : 'a' + d - 10); v /= base; }
    sPuts(fd, b + i);
}

void signalHandler(int sig, siginfo_t *info, void *)
{
    if (g_crashing.exchange(1) == 0) {
        char path[1200];
        std::strncpy(path, g_crashDirA, sizeof(path) - 64);
        path[sizeof(path) - 64] = 0;
        char *e = path + std::strlen(path);
        const unsigned long long now = static_cast<unsigned long long>(::time(nullptr));
        std::strcpy(e, "/crash-");
        e += 7;
        char num[24];
        int i = 23;
        num[i] = 0;
        unsigned long long v = now;
        do { num[--i] = static_cast<char>('0' + v % 10); v /= 10; } while (v && i > 0);
        std::strcpy(e, num + i);
        std::strcat(path, ".txt");
        const int fd = ::open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (fd >= 0) {
            sPuts(fd, "MobilityLab GCS " ML_GCS_VERSION " crash record\nkind: signal ");
            sNum(fd, static_cast<unsigned>(sig));
            sPuts(fd, sig == SIGSEGV ? " (SIGSEGV)" : sig == SIGABRT ? " (SIGABRT)" : sig == SIGBUS ? " (SIGBUS)" : sig == SIGFPE ? " (SIGFPE)" : sig == SIGILL ? " (SIGILL)" : "");
            sPuts(fd, "\ntime (unix): ");
            sNum(fd, now);
            if (info) {
                sPuts(fd, "\naddress: 0x");
                sNum(fd, reinterpret_cast<unsigned long long>(info->si_addr), 16);
            }
            sPuts(fd, "\nstack:\n");
            void *frames[64];
            const int n = backtrace(frames, 64);
            backtrace_symbols_fd(frames, n, fd);
            ::close(fd);
        }
    }
    ::raise(sig);                      // SA_RESETHAND: the default action ends the process as before
}
#endif

void terminateHandler()
{
#ifdef Q_OS_WIN
    if (g_crashing.exchange(1) == 0) {
        writeCrash(nullptr, "std::terminate (uncaught C++ exception)");
    }
#endif
    std::abort();
}

} // namespace

/*===========================================================================*/

void MLCrash::install()
{
    if (g_instance) {
        return;
    }
    if (qEnvironmentVariableIsSet("MLGCS_PORTABLE_DIR")) {
        g_logDir = QDir(qEnvironmentVariable("MLGCS_PORTABLE_DIR")).filePath(QStringLiteral("data/Logs"));
    } else {
        g_logDir = QDir(QStandardPaths::writableLocation(QStandardPaths::AppDataLocation)).filePath(QStringLiteral("Logs"));
    }
    QDir().mkpath(g_logDir);
    g_markerPath = QDir(g_logDir).filePath(QStringLiteral("running.json"));
    QFile pm(g_markerPath);
    if (pm.open(QIODevice::ReadOnly)) {
        g_prevMarker = QString::fromUtf8(pm.readAll());
        pm.close();
    }
    prune(g_logDir, QStringLiteral("session-*.log"), kKeepSessions - 1);
    prune(g_logDir, QStringLiteral("crash-*.txt"), kKeepCrashes);
    prune(g_logDir, QStringLiteral("crash-*.dmp"), 3);          // dumps are large: the 3 newest
    g_sessionPath = QDir(g_logDir).filePath(QStringLiteral("session-%1.log").arg(QDateTime::currentDateTime().toString(QStringLiteral("yyyyMMdd-HHmmss"))));
    g_log = new QFile(g_sessionPath);
    if (!g_log->open(QIODevice::WriteOnly | QIODevice::Append | QIODevice::Text)) {
        delete g_log;
        g_log = nullptr;
    } else {
        g_log->write(QStringLiteral("MobilityLab GCS %1 session %2 (Qt %3, %4)\n")
                         .arg(QStringLiteral(ML_GCS_VERSION), QDateTime::currentDateTime().toString(Qt::ISODate), QString::fromLatin1(qVersion()),
                              QSysInfo::prettyProductName()).toUtf8());
        g_log->flush();
    }
#ifdef Q_OS_WIN
    {
        const QString nd = QDir::toNativeSeparators(g_logDir);
        if (nd.size() < MAX_PATH - 40) {
            const int n = nd.toWCharArray(g_crashDirW);
            g_crashDirW[n] = 0;
        } else {
            GetTempPathW(MAX_PATH - 40, g_crashDirW);    // a very long profile path: the temp folder
        }
    }
    g_prevUef = SetUnhandledExceptionFilter(unhandledFilter);
    std::signal(SIGABRT, abortHandler);
    _set_purecall_handler(purecallHandler);
#else
    const QByteArray d = QFile::encodeName(g_logDir);
    std::strncpy(g_crashDirA, d.constData(), sizeof(g_crashDirA) - 1);
    static char altStack[64 * 1024];
    stack_t ss = {};
    ss.ss_sp = altStack;
    ss.ss_size = sizeof(altStack);
    sigaltstack(&ss, nullptr);
    struct sigaction sa = {};
    sa.sa_sigaction = signalHandler;
    sa.sa_flags = SA_SIGINFO | SA_RESETHAND | SA_ONSTACK;
    sigemptyset(&sa.sa_mask);
    for (int s : {SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGABRT}) {
        sigaction(s, &sa, nullptr);
    }
    void *warm[2];
    backtrace(warm, 2);                // loads libgcc now, not inside the signal handler
#endif
    std::set_terminate(terminateHandler);
    g_prevHandler = qInstallMessageHandler(messageHandler);
    g_instance = new MLCrash(qApp);
}

MLCrash *MLCrash::instance()
{
    return g_instance;
}

MLCrash::MLCrash(QObject *parent)
    : QObject(parent)
{
    _examinePrevious();
    QJsonObject m;
    m.insert(QStringLiteral("start"), QDateTime::currentDateTime().toString(Qt::ISODate));
    m.insert(QStringLiteral("version"), QStringLiteral(ML_GCS_VERSION));
    m.insert(QStringLiteral("session"), g_sessionPath);
    m.insert(QStringLiteral("pid"), static_cast<qint64>(QCoreApplication::applicationPid()));
    QFile f(g_markerPath);
    if (f.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        f.write(QJsonDocument(m).toJson(QJsonDocument::Compact));
    }
    if (qApp) {
        connect(qApp, &QCoreApplication::aboutToQuit, this, []() {
            QFile::remove(g_markerPath);   // a normal end: the next start shows nothing
            qCWarning(MLCrashLog).noquote() << "MLCRASH normal exit";
        });
    }
    if (qEnvironmentVariableIsSet("MLGCS_CRASH_SELFTEST")) {
        const int s = qEnvironmentVariableIntValue("MLGCS_CRASH_SELFTEST");
        QTimer::singleShot(qMax(3, s) * 1000, this, &MLCrash::selfTestCrash);
    }
}

MLCrash::~MLCrash() = default;

void MLCrash::_examinePrevious()
{
    if (g_prevMarker.isEmpty()) {
        return;
    }
    const QJsonObject o = QJsonDocument::fromJson(g_prevMarker.toUtf8()).object();
    _prevAbnormal = true;
    _prevStart = o.value(QStringLiteral("start")).toString();
    _prevVersion = o.value(QStringLiteral("version")).toString();
    const QDateTime started = QDateTime::fromString(_prevStart, Qt::ISODate);
    // the crash record written by that run, if any
    const QFileInfoList crashes = QDir(g_logDir).entryInfoList(QStringList{QStringLiteral("crash-*.txt")}, QDir::Files, QDir::Time);
    for (const QFileInfo &fi : crashes) {
        if (!started.isValid() || fi.lastModified() >= started.addSecs(-2)) {
            _crashFile = fi.absoluteFilePath();
            QFile f(_crashFile);
            if (f.open(QIODevice::ReadOnly)) {
                const QStringList lines = QString::fromUtf8(f.read(20000)).split(QLatin1Char('\n'));
                QStringList keep;
                for (const QString &l : lines) {
                    const QString t = l.trimmed();
                    if (t.startsWith(QLatin1String("kind:")) || t.startsWith(QLatin1String("exception:")) || t.startsWith(QLatin1String("access violation:"))
                        || t.startsWith(QLatin1String("address:")) || t.startsWith(QLatin1String("#00")) || t.startsWith(QLatin1String("#01"))) {
                        keep << t;
                    }
                }
                _crashSummary = keep.join(QLatin1Char('\n'));
            }
            break;
        }
    }
    const QString prevSession = o.value(QStringLiteral("session")).toString();
    QFile s(prevSession);
    if (s.open(QIODevice::ReadOnly)) {
        if (s.size() > 16000) {
            s.seek(s.size() - 16000);
        }
        QStringList lines = QString::fromUtf8(s.readAll()).split(QLatin1Char('\n'), Qt::SkipEmptyParts);
        if (lines.size() > 40) {
            lines = lines.mid(lines.size() - 40);
        }
        _prevLogTail = lines.join(QLatin1Char('\n'));
    }
    qCWarning(MLCrashLog).noquote() << "MLCRASH previous run did not end normally: started" << _prevStart << "version" << _prevVersion
                                    << "crash record" << (_crashFile.isEmpty() ? QStringLiteral("none") : _crashFile);
}

QString MLCrash::logDir() const { return g_logDir; }
QString MLCrash::sessionLog() const { return g_sessionPath; }

QVariantList MLCrash::records() const
{
    QVariantList out;
    const QFileInfoList l = QDir(g_logDir).entryInfoList(QStringList{QStringLiteral("crash-*.txt"), QStringLiteral("session-*.log")}, QDir::Files, QDir::Time);
    for (int i = 0; i < l.size() && out.size() < 20; i++) {
        out.append(QVariantMap{{QStringLiteral("name"), l[i].fileName()}, {QStringLiteral("path"), l[i].absoluteFilePath()},
                               {QStringLiteral("time"), l[i].lastModified().toString(QStringLiteral("yyyy-MM-dd HH:mm:ss"))},
                               {QStringLiteral("size"), l[i].size()}, {QStringLiteral("crash"), l[i].fileName().startsWith(QLatin1String("crash-"))}});
    }
    return out;
}

void MLCrash::dismiss()
{
    if (_prevAbnormal) {
        _prevAbnormal = false;
        emit changed();
    }
}

void MLCrash::openLogDir() const
{
    QDesktopServices::openUrl(QUrl::fromLocalFile(g_logDir));
}

QString MLCrash::readFile(const QString &path, int maxBytes) const
{
    // only files of the log folder
    if (!QFileInfo(path).absoluteFilePath().startsWith(QFileInfo(g_logDir).absoluteFilePath())) {
        return QString();
    }
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) {
        return QString();
    }
    if (f.size() > maxBytes) {
        f.seek(f.size() - maxBytes);
    }
    return QString::fromUtf8(f.readAll());
}

void MLCrash::selfTestCrash()
{
    qCWarning(MLCrashLog).noquote() << "MLCRASH selftest: crashing on purpose";
    volatile int *p = nullptr;
    *p = 1;
}
