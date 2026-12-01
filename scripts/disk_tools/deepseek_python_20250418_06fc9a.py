import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
from docx import Document
from difflib import Differ
import pandas as pd
import os
import sys
import logging
from datetime import datetime

# ============= نظام تسجيل الأخطاء =============
def setup_logging():
    """تهيئة نظام تسجيل الأخطاء"""
    logging.basicConfig(
        filename='comparator_errors.log',
        level=logging.ERROR,
        format='%(asctime)s - %(levelname)s - %(message)s',
        encoding='utf-8'
    )

def log_exception(exc_type, exc_value, exc_traceback):
    """تسجيل الأخطاء غير الملتقطة"""
    logging.error(
        "Uncaught exception",
        exc_info=(exc_type, exc_value, exc_traceback))
    messagebox.showerror(
        "خطأ غير متوقع",
        "حدث خطأ شديد. راجع ملف comparator_errors.log للتفاصيل")

# ============= الكود الرئيسي =============
class AdvancedDocxComparator:
    def __init__(self, root):
        self.root = root
        self.setup_ui()
        self.setup_global_exception_handler()

    def setup_global_exception_handler(self):
        """التعامل مع جميع الاستثناءات الغير مقتولة"""
        sys.excepthook = log_exception

    def setup_ui(self):
        """تهيئة واجهة المستخدم"""
        self.root.title("مقارنة النصوص الطبية - الإصدار الاحترافي")
        self.root.geometry("1200x800")

        # إطارات الواجهة
        control_frame = ttk.Frame(self.root)
        control_frame.pack(fill=tk.X, padx=10, pady=5)

        display_frame = ttk.Frame(self.root)
        display_frame.pack(fill=tk.BOTH, expand=True)

        # عناصر التحكم
        buttons = [
            ("تحميل ABBYY", self.load_abbyy),
            ("تحميل Readiris", self.load_readiris),
            ("مقارنة تلقائية", self.compare_docs),
            ("حفظ النتائج", self.save_results),
            ("تصدير LOG", self.export_log)
        ]

        for text, cmd in buttons:
            ttk.Button(control_frame, text=text, command=cmd).pack(side=tk.LEFT, padx=5)

        # مناطق النص
        self.text_abbyy = self.create_text_widget(display_frame, "نصوص ABBYY")
        self.text_readiris = self.create_text_widget(display_frame, "نصوص Readiris")
        self.text_results = self.create_text_widget(display_frame, "نتائج المقارنة", height=15)

        # شريط الحالة
        self.status = ttk.Label(self.root, text="جاهز", relief=tk.SUNKEN)
        self.status.pack(fill=tk.X, padx=10, pady=5)

    def create_text_widget(self, parent, label, height=30):
        """إنشاء عنصر نصي مع عنوان"""
        frame = ttk.LabelFrame(parent, text=label)
        frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5)
        
        text_widget = scrolledtext.ScrolledText(
            frame,
            wrap=tk.WORD,
            font=('Arial', 11),
            height=height
        )
        text_widget.pack(fill=tk.BOTH, expand=True)
        return text_widget

    def load_document(self, target):
        """تحميل ملف DOCX"""
        try:
            file_path = filedialog.askopenfilename(filetypes=[("ملفات Word", "*.docx")])
            if not file_path:
                return

            doc = Document(file_path)
            text = "\n".join(para.text for para in doc.paragraphs if para.text.strip())

            if target == "abbyy":
                self.abbyy_doc = doc
                self.text_abbyy.delete(1.0, tk.END)
                self.text_abbyy.insert(tk.END, text)
            else:
                self.readiris_doc = doc
                self.text_readiris.delete(1.0, tk.END)
                self.text_readiris.insert(tk.END, text)

            self.status.config(text=f"تم تحميل: {os.path.basename(file_path)}")
            
        except Exception as e:
            logging.error(f"Error loading {target} file", exc_info=True)
            messagebox.showerror("خطأ", f"فشل تحميل الملف:\n{str(e)}")

    def load_abbyy(self):
        self.load_document("abbyy")

    def load_readiris(self):
        self.load_document("readiris")

    def compare_docs(self):
        """مقارنة بين الملفات"""
        try:
            if not hasattr(self, 'abbyy_doc') or not hasattr(self, 'readiris_doc'):
                raise ValueError("يجب تحميل الملفين أولاً")

            diff = Differ()
            abbyy_lines = [p.text for p in self.abbyy_doc.paragraphs if p.text.strip()]
            readiris_lines = [p.text for p in self.readiris_doc.paragraphs if p.text.strip()]

            comparison = list(diff.compare(abbyy_lines, readiris_lines))
            self.current_comparison = comparison
            
            self.text_results.delete(1.0, tk.END)
            for line in comparison:
                self.text_results.insert(tk.END, line + "\n")
                
            self.status.config(text="تمت المقارنة بنجاح")
            
        except Exception as e:
            logging.error("Comparison failed", exc_info=True)
            messagebox.showerror("خطأ", f"فشل المقارنة:\n{str(e)}")

    def save_results(self):
        """حفظ النتائج"""
        try:
            if not hasattr(self, 'current_comparison'):
                raise ValueError("لا توجد نتائج للحفظ")

            file_path = filedialog.asksaveasfilename(
                defaultextension=".xlsx",
                filetypes=[("Excel", "*.xlsx"), ("Text", "*.txt")]
            )
            
            if not file_path:
                return

            if file_path.endswith('.xlsx'):
                df = pd.DataFrame({
                    "ABBYY": [p.text for p in self.abbyy_doc.paragraphs],
                    "Readiris": [p.text for p in self.readiris_doc.paragraphs],
                    "الاختلاف": self.current_comparison
                })
                df.to_excel(file_path, index=False)
            else:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write("\n".join(self.current_comparison))

            self.status.config(text=f"تم الحفظ في: {file_path}")
            
        except Exception as e:
            logging.error("Saving failed", exc_info=True)
            messagebox.showerror("خطأ", f"فشل الحفظ:\n{str(e)}")

    def export_log(self):
        """تصدير ملف الأخطاء"""
        try:
            log_path = filedialog.asksaveasfilename(
                defaultextension=".log",
                filetypes=[("Log Files", "*.log")]
            )
            
            if os.path.exists('comparator_errors.log'):
                os.replace('comparator_errors.log', log_path)
                self.status.config(text=f"تم تصدير السجل إلى: {log_path}")
            else:
                raise FileNotFoundError("لا يوجد ملف سجل أخطاء")
                
        except Exception as e:
            logging.error("Log export failed", exc_info=True)
            messagebox.showerror("خطأ", f"فشل تصدير السجل:\n{str(e)}")

# ============= التشغيل الرئيسي =============
if __name__ == "__main__":
    try:
        setup_logging()
        root = tk.Tk()
        
        # تحسين المظهر للعربية
        style = ttk.Style()
        style.configure('TButton', font=('Arial', 12))
        style.configure('TLabelFrame', font=('Arial', 11, 'bold'))
        
        app = AdvancedDocxComparator(root)
        root.mainloop()
        
    except Exception as e:
        logging.critical("Application crash", exc_info=True)
        messagebox.showerror(
            "انهيار البرنامج",
            f"حدث خطأ حرج. راجع comparator_errors.log\n{str(e)}")