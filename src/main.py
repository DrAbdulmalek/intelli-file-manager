"""نقطة الدخول الرئيسية لتطبيق IntelliFile

يدعم ثلاثة أوضاع تشغيل:
1. واجهة رسومية (GUI) - افتراضي إذا توفرت PySide6
2. واجهة سطر أوامر (CLI)
3. وضع الخدمة (API Server)
"""
import sys
import logging
import argparse
from pathlib import Path


def setup_logging(verbose: bool = False):
    """تهيئة نظام التسجيل

    ملاحظة: لا تنشئ هذه الدالة مجلد البيانات — يجب ضمان وجود ~/.intellifile
    (أي data_dir.mkdir) قبل استدعائها، وإلا فشل FileHandler في أول تشغيل.
    """
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(
                str(Path.home() / ".intellifile" / "app.log"),
                encoding="utf-8",
            ),
        ],
    )


def main():
    """نقطة الدخول الرئيسية"""
    from src import __version__

    parser = argparse.ArgumentParser(
        prog="intellifile",
        description="IntelliFile - تطبيق تصنيف الملفات الذكي | Smart File Classifier",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="تفعيل السجلات التفصيلية")
    parser.add_argument("--version", action="version", version=f"IntelliFile v{__version__}")
    parser.add_argument("--no-gui", action="store_true", help="تشغيل بدون واجهة رسومية")
    parser.add_argument("--cli", action="store_true", help="تشغيل واجهة سطر الأوامر")
    parser.add_argument("--web", action="store_true", help="تشغيل خادم الويب فقط")
    parser.add_argument("--config", type=str, default=None, help="مسار ملف إعدادات مخصص")

    subparsers = parser.add_subparsers(dest="command", help="الأوامر المتاحة")

    # أمر التصنيف
    classify_parser = subparsers.add_parser("classify", help="تصنيف ملف أو مجلد")
    classify_parser.add_argument("path", help="مسار الملف أو المجلد")
    classify_parser.add_argument("--output", "-o", help="مجلد الإخراج")
    classify_parser.add_argument("--auto", action="store_true", help="تصنيف تلقائي بدون تأكيد")
    classify_parser.add_argument("--model", default=None, help="نموذج AI المطلوب")

    # أمر التنظيم
    organize_parser = subparsers.add_parser("organize", help="تنظيم الملفات في مجلدات")
    organize_parser.add_argument("path", help="مسار المجلد")
    organize_parser.add_argument("--dry-run", action="store_true", help="عرض ما سيحدث بدون تنفيذ")

    # أمر البحث
    search_parser = subparsers.add_parser("search", help="بحث دلالي في الملفات")
    search_parser.add_argument("query", help="نص البحث")
    search_parser.add_argument("path", nargs="?", default=".", help="مسار البحث")

    # أمر الكشف عن المكررات
    dup_parser = subparsers.add_parser("duplicates", help="كشف الملفات المكررة")
    dup_parser.add_argument("path", help="مسار المجلد")

    # أمر الإحصائيات
    stats_parser = subparsers.add_parser("stats", help="إحصائيات الملفات")
    stats_parser.add_argument("path", nargs="?", default=".", help="مسار المجلد")

    # أمر المحادثة
    chat_parser = subparsers.add_parser("chat", help="محادثة مع المساعد الذكي")
    chat_parser.add_argument("--model", default=None, help="نموذج AI")

    # أمر التحكم الصوتي
    voice_parser = subparsers.add_parser("voice", help="التحكم الصوتي")
    voice_parser.add_argument("--timeout", type=int, default=10, help="مدة الاستماع بالثواني")

    # أمر RAG
    rag_parser = subparsers.add_parser("rag", help="محرك RAG للإجابة عن أسئلة")
    rag_parser.add_argument("query", help="السؤال")
    rag_parser.add_argument("--path", nargs="?", default=".", help="مسار الملفات")

    # أمر أرشفة المصادر (قراءة فقط — وثيقة التصميم docs/SOURCE_ARCHIVE_DESIGN.md)
    sa_parser = subparsers.add_parser(
        "source-archive",
        help="وضع أرشفة المصادر: ingest/sort/report للقراءة فقط",
    )
    sa_sub = sa_parser.add_subparsers(dest="sa_stage")
    sa_ingest = sa_sub.add_parser(
        "ingest", help="إدخال مجلد مصدر: جرد وبصمات SHA-256 دون أي كتابة على المصدر")
    sa_ingest.add_argument(
        "--source", action="append", required=True,
        help="مجلد المصدر المفرَّغ (يمكن تكرار الخيار لعدة مصادر)")
    sa_ingest.add_argument(
        "--workspace", required=True,
        help="مجلد العمل الذي يُكتب فيه الفهرس والتقارير (خارج مجلدات المصادر)")
    sa_ingest.add_argument(
        "--id", action="append", default=None,
        help="معرّف كل مصدر بالترتيب نفسه مثل CD-0001 (اختياري، الافتراضي اسم المجلد)")
    sa_report = sa_sub.add_parser(
        "report", help="تقرير الجودة والتكرار التام عبر المصادر المدخلة")
    sa_report.add_argument(
        "--workspace", required=True, help="مجلد العمل نفسه المستخدم في ingest")
    sa_sort = sa_sub.add_parser(
        "sort", help="خطة فرز من سجلات ingest داخل workspace فقط — بلا نقل أو حذف أو عزل")
    sa_sort.add_argument("--workspace", required=True, help="مجلد العمل")
    sa_export = sa_sub.add_parser(
        "export", help="حزم تصدير داخل workspace فقط ببوابتي الحقوق وPII — بلا أي رفع خارجي")
    sa_export.add_argument("--workspace", required=True, help="مجلد العمل")

    args = parser.parse_args()

    # إنشاء مجلد البيانات — يجب أن يسبق تهيئة التسجيل: setup_logging يفتح
    # FileHandler على ~/.intellifile/app.log فينهار بـ FileNotFoundError في أول تشغيل.
    data_dir = Path.home() / ".intellifile"
    data_dir.mkdir(parents=True, exist_ok=True)

    # تهيئة التسجيل
    setup_logging(args.verbose)
    logger = logging.getLogger("intellifile")

    # تحميل الإعدادات
    from src.core.config import Config
    config = Config.load(args.config)

    # إذا تم تحديد أمر فرعي - تنفيذه عبر CLI
    if args.command:
        from src.core.agent_cli import AgentCLI
        cli = AgentCLI()

        # بناء قائمة الأوامر
        cmd_args = [args.command]
        if args.command == "source-archive":
            # تمرير صريح بأسماء الخيارات: الحلقة العامة أدناه مصممة للأوامر
            # القديمة الموضعية وتمرر قيم الخيارات الاختيارية بلا أسمائها،
            # بينما كل خيارات أرشفة المصادر اختيارية ذات قيم (أو قوائم
            # قابلة للتكرار) فتُمرر أسماؤها كما هي، والقوائم عنصراً عنصراً.
            cmd_args.append(getattr(args, "sa_stage", None) or "")
            for key, val in vars(args).items():
                if key in ("command", "sa_stage", "verbose", "no_gui",
                           "cli", "web", "config"):
                    continue
                if val is None or val is False:
                    continue
                flag = "--" + key.replace("_", "-")
                if isinstance(val, bool):
                    cmd_args.append(flag)
                elif isinstance(val, (list, tuple)):
                    for item in val:
                        cmd_args.extend([flag, str(item)])
                else:
                    cmd_args.extend([flag, str(val)])
        else:
            # الحلقة العامة كما هي — لا تغيير سلوك للأوامر القائمة
            for key in vars(args):
                if key in ("command", "verbose", "no_gui", "cli", "web", "config"):
                    continue
                val = getattr(args, key)
                if val is not None and val is not False:
                    if isinstance(val, bool) and val:
                        cmd_args.append(f"--{key.replace('_', '-')}")
                    elif isinstance(val, bool):
                        continue
                    else:
                        cmd_args.append(str(val))

        result = cli.execute_command(args.command, cmd_args[1:])
        if not result.get("success"):
            print(f"\nخطأ: {result.get('error', 'غير معروف')}")
            sys.exit(1)
        return

    # الوضع التلقائي
    if args.web:
        _start_web_server(config, logger)
    elif args.cli or args.no_gui:
        from src.core.agent_cli import AgentCLI
        AgentCLI().parser.print_help()
    else:
        # محاولة تشغيل الواجهة الرسومية
        try:
            _start_gui(config, logger)
        except ImportError:
            logger.info("PySide6 غير متوفرة - التبديل إلى وضع CLI")
            from src.core.agent_cli import AgentCLI
            AgentCLI().parser.print_help()


def _start_gui(config, logger):
    """بدء واجهة سطح المكتب الرسومية"""
    try:
        from PySide6.QtWidgets import QApplication
        from src import __version__
        from src.gui.main_window import MainWindow
    except ImportError as e:
        logger.error(f"لا يمكن تشغيل الواجهة الرسومية: {e}")
        raise

    app = QApplication(sys.argv)
    app.setApplicationName("IntelliFile")
    app.setApplicationVersion(__version__)

    window = MainWindow(config)
    window.show()

    sys.exit(app.exec())


def _start_web_server(config, logger):
    """بدء خادم API + خادم الويب"""
    import subprocess
    import threading

    web_dir = Path(__file__).parent.parent / "web"

    # Start FastAPI backend on port 8421
    def run_api():
        try:
            import uvicorn
            from src.api.server import app
            # SECURITY: Bind to localhost only by default.
            # Use INTELLIFILE_HOST=0.0.0.0 only if you explicitly want
            # network access and have set up authentication.
            import os
            host = os.getenv("INTELLIFILE_HOST", "127.0.0.1")
            if host != "127.0.0.1":
                logger.warning(
                    "SECURITY: API server bound to %s — ensure authentication is configured!",
                    host,
                )
            logger.info("Starting IntelliFile API server on http://%s:8421", host)
            uvicorn.run(app, host=host, port=8421, log_level="info")
        except Exception as e:
            logger.error(f"خطأ في خادم API: {e}")

    api_thread = threading.Thread(target=run_api, daemon=True)
    api_thread.start()

    if web_dir.exists():
        logger.info("جاري بدء خادم الويب...")
        logger.info("افتح http://localhost:3000 في المتصفح")
        logger.info("API docs: http://localhost:8421/api/docs")
        try:
            subprocess.run(["npm", "run", "dev"], cwd=str(web_dir), check=True)
        except FileNotFoundError:
            logger.error("npm غير موجود. تأكد من تثبيت Node.js")
            logger.info("API server still running at http://localhost:8421")
            # Keep API server running even without frontend
            api_thread.join()
        except subprocess.CalledProcessError as e:
            logger.error(f"خطأ في تشغيل خادم الويب: {e}")
            logger.info("API server still running at http://localhost:8421")
            api_thread.join()
    else:
        logger.info("مجلد الويب غير موجود — تشغيل API server فقط")
        logger.info("API: http://localhost:8421 | Docs: http://localhost:8421/api/docs")
        api_thread.join()


if __name__ == "__main__":
    main()
