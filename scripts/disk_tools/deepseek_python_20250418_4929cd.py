import logging
from logging.handlers import RotatingFileHandler
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import sys
import traceback

class AdvancedDocxComparator:
    def __init__(self, root):
        self.root = root
        try:
            # إعداد نظام التسجيل أولاً
            self.setup_logging()
            
            # ثم إعداد الواجهة
            self.create_widgets()
            
            # أخيراً إعداد معالج الأخطاء
            sys.excepthook = self.handle_uncaught_exception
            
            self.current_comparison = None
            self.abbyy_text = ""
            self.readiris_text = ""
            
        except Exception as e:
            self.logger.critical("فشل في تهيئة التطبيق", exc_info=True)
            messagebox.showerror("خطأ حرج", "تعذر تهيئة التطبيق. راجع ملف السجل.")
            self.root.destroy()

    def setup_logging(self):
        """تهيئة نظام تسجيل الأخطاء بشكل آمن"""
        try:
            # إنشاء مجلد السجلات إذا لم يكن موجوداً
            log_dir = "app_logs"
            os.makedirs(log_dir, exist_ok=True)
            
            log_path = os.path.join(log_dir, "comparator_errors.log")
            
            self.logger = logging.getLogger()
            self.logger.setLevel(logging.ERROR)
            
            # إزالة أي معالجات موجودة مسبقاً
            for handler in self.logger.handlers[:]:
                self.logger.removeHandler(handler)
                handler.close()
            
            # معالج للتدوير التلقائي
            handler = RotatingFileHandler(
                log_path,
                maxBytes=2*1024*1024,  # 2MB
                backupCount=5,
                encoding='utf-8'
            )
            
            formatter = logging.Formatter(
                '%(asctime)s - %(levelname)s - %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
            handler.setFormatter(formatter)
            
            self.logger.addHandler(handler)
            
            # معالج لإظهار الأخطاء في الكونسول أيضاً
            console_handler = logging.StreamHandler()
            console_handler.setFormatter(formatter)
            self.logger.addHandler(console_handler)
            
        except Exception as e:
            # إذا فشل نظام التسجيل، استخدم تسجيل أساسي
            logging.basicConfig(
                level=logging.ERROR,
                format='%(asctime)s - %(levelname)s - %(message)s'
            )
            self.logger = logging.getLogger()
            self.logger.error("فشل في إعداد نظام التسجيل المخصص", exc_info=True)
            raise

    def handle_uncaught_exception(self, exc_type, exc_value, exc_traceback):
        """معالجة جميع الأخطاء غير الملتقطة"""
        try:
            error_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
            self.logger.critical(f"خطأ غير متوقع:\n{error_msg}")
            
            # عرض رسالة خطأ للمستخدم
            messagebox.showerror(
                "خطأ غير متوقع",
                "حدث خطأ شديد. تم تسجيل التفاصيل في ملف السجل.\n\n"
                f"الخطأ: {str(exc_value)}"
            )
            
        except Exception as log_exc:
            # إذا فشل تسجيل الخطأ، حاول تسجيله بشكل أساسي
            logging.basicConfig(level=logging.ERROR)
            logging.critical("فشل في معالجة الخطأ غير الملتقط", exc_info=log_exc)
            logging.critical("الخطأ الأصلي:", exc_info=(exc_type, exc_value, exc_traceback))
            
        finally:
            # لا تغلق التطبيق تلقائياً، فقط أبلغ المستخدم
            pass

    def create_widgets(self):
        """إنشاء واجهة المستخدم"""
        try:
            # ... (ابقاء كود الواجهة كما هو من الإصدار السابق)
            
        except Exception as e:
            self.logger.error("فشل في إنشاء الواجهة", exc_info=True)
            raise

    # ... (ابقاء باقي الدوال كما هي من الإصدار السابق)

if __name__ == "__main__":
    try:
        # تهيئة التطبيق الأساسية
        root = tk.Tk()
        root.title("مقارنة النصوص الطبية - نظام تسجيل محسن")
        
        # تحسين العرض لشاشات عالية الدقة
        if sys.platform == 'win32':
            try:
                from ctypes import windll
                windll.shcore.SetProcessDpiAwareness(1)
            except:
                pass
        
        # تشغيل التطبيق الرئيسي
        app = AdvancedDocxComparator(root)
        
        # إظهار رسالة ترحيبية
        root.after(100, lambda: root.iconify())  # تصغير النافذة مؤقتاً لضمان ظهور الرسالة
        root.after(150, lambda: messagebox.showinfo("مرحباً", "تم تحميل التطبيق بنجاح"))
        root.after(200, lambda: root.deiconify())  # إعادة إظهار النافذة
        
        root.mainloop()
        
    except Exception as e:
        # هذا الخط الاحتياطي لالتقاط أي أخطاء في التهيئة الرئيسية
        logging.basicConfig(level=logging.ERROR)
        logging.critical("فشل تشغيل التطبيق", exc_info=True)
        messagebox.showerror(
            "خطأ فادح", 
            "تعذر تشغيل التطبيق. الرجاء التحقق من:\n"
            "1. وجود مساحة كافية على القرص\n"
            "2. صلاحيات الكتابة للمجلد الحالي\n"
            "3. ملفات السجل في مجلد app_logs"
        )