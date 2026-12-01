#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from docx import Document
from difflib import SequenceMatcher
import arabic_reshaper
from bidi.algorithm import get_display
import json
import os

class OCRMergerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("أداة دمج OCR الذكية")
        self.root.geometry("900x700")
        
        # تحميل تفضيلات المستخدم
        self.prefs = self.load_preferences()
        
        # واجهة المستخدم
        self.setup_ui()
        
        # بيانات التطبيق
        self.current_para = 0
        self.total_paras = 0
        self.merged_text = []
        self.choices_history = []
        
    def setup_ui(self):
        """بناء واجهة المستخدم"""
        # إطارات رئيسية
        control_frame = ttk.Frame(self.root)
        control_frame.pack(fill=tk.X, padx=10, pady=5)
        
        display_frame = ttk.Frame(self.root)
        display_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        # عناصر التحكم
        ttk.Button(control_frame, text="تحميل ملفات", command=self.load_files).pack(side=tk.LEFT)
        ttk.Button(control_frame, text="حفظ النتيجة", command=self.save_result).pack(side=tk.LEFT)
        ttk.Button(control_frame, text="تعلم من هذا الخيار", command=self.learn_choice).pack(side=tk.RIGHT)
        
        self.progress = ttk.Progressbar(control_frame, orient=tk.HORIZONTAL, mode='determinate')
        self.progress.pack(fill=tk.X, expand=True, padx=10)
        
        # عرض النصوص
        self.text_abbyy = tk.Text(display_frame, wrap=tk.WORD, font=('Arial', 11))
        self.text_abbyy.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        self.text_iris = tk.Text(display_frame, wrap=tk.WORD, font=('Arial', 11))
        self.text_iris.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        # أزرار الاختيار
        btn_frame = ttk.Frame(self.root)
        btn_frame.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Button(btn_frame, text="اختر ABBYY", command=lambda: self.select_version('abbyy')).pack(side=tk.LEFT)
        ttk.Button(btn_frame, text="اختر Readiris", command=lambda: self.select_version('iris')).pack(side=tk.LEFT)
        ttk.Button(btn_frame, text="تعديل يدوي", command=self.edit_manual).pack(side=tk.LEFT)
        ttk.Button(btn_frame, text="تخطي", command=self.skip_para).pack(side=tk.LEFT)
        
        # شريط الحالة
        self.status = ttk.Label(self.root, text="جاهز", relief=tk.SUNKEN)
        self.status.pack(fill=tk.X)
        
    def load_preferences(self):
        """تحميل التفضيلات السابقة"""
        try:
            with open('ocr_prefs.json', 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return {'auto_rules': {}, 'user_choices': {}}
    
    def save_preferences(self):
        """حفظ التفضيلات"""
        with open('ocr_prefs.json', 'w', encoding='utf-8') as f:
            json.dump(self.prefs, f, ensure_ascii=False, indent=2)
    
    def load_files(self):
        """تحميل ملفات Word"""
        abbyy_path = filedialog.askopenfilename(title="حدد ملف ABBYY", filetypes=[("Word Files", "*.docx")])
        iris_path = filedialog.askopenfilename(title="حدد ملف Readiris", filetypes=[("Word Files", "*.docx")])
        
        if not abbyy_path or not iris_path:
            return
            
        try:
            self.doc_abbyy = Document(abbyy_path)
            self.doc_iris = Document(iris_path)
            
            self.total_paras = max(len(self.doc_abbyy.paragraphs), len(self.doc_iris.paragraphs))
            self.merged_text = [""] * self.total_paras
            self.choices_history = []
            
            self.show_paragraph(0)
            self.update_progress()
            
            self.status.config(text=f"تم تحميل الملفات - {self.total_paras} فقرة")
        except Exception as e:
            messagebox.showerror("خطأ", f"فشل تحميل الملفات: {str(e)}")
    
    def show_paragraph(self, para_num):
        """عرض الفقرة الحالية"""
        if para_num >= self.total_paras:
            messagebox.showinfo("انتهاء", "تم معالجة جميع الفقرات")
            return
            
        self.current_para = para_num
        
        # مسح الصناديق النصية
        self.text_abbyy.delete(1.0, tk.END)
        self.text_iris.delete(1.0, tk.END)
        
        # عرض النصوص مع دعم العربية
        abbyy_text = self.doc_abbyy.paragraphs[para_num].text if para_num < len(self.doc_abbyy.paragraphs) else ""
        iris_text = self.doc_iris.paragraphs[para_num].text if para_num < len(self.doc_iris.paragraphs) else ""
        
        self.text_abbyy.insert(tk.END, self.format_arabic(abbyy_text))
        self.text_iris.insert(tk.END, self.format_arabic(iris_text))
        
        # تمييز الاختلافات
        self.highlight_differences(abbyy_text, iris_text)
    
    def format_arabic(self, text):
        """تنسيق النص العربي للعرض"""
        reshaped = arabic_reshaper.reshape(text)
        return get_display(reshaped)
    
    def highlight_differences(self, text1, text2):
        """تمييز الاختلافات بين النصين"""
        matcher = SequenceMatcher(None, text1, text2)
        
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag != 'equal':
                start = f"1.{i1}"
                end = f"1.{i2}"
                self.text_abbyy.tag_add("diff", start, end)
                
                start = f"1.{j1}"
                end = f"1.{j2}"
                self.text_iris.tag_add("diff", start, end)
        
        self.text_abbyy.tag_config("diff", background="#ffdddd")
        self.text_iris.tag_config("diff", background="#ffdddd")
    
    def select_version(self, version):
        """اختيار نسخة معينة"""
        if version == 'abbyy':
            text = self.doc_abbyy.paragraphs[self.current_para].text if self.current_para < len(self.doc_abbyy.paragraphs) else ""
        else:
            text = self.doc_iris.paragraphs[self.current_para].text if self.current_para < len(self.doc_iris.paragraphs) else ""
            
        self.merged_text[self.current_para] = text
        self.choices_history.append((self.current_para, version))
        self.next_paragraph()
    
    def edit_manual(self):
        """فتح محرر للنص المعدل"""
        edit_win = tk.Toplevel(self.root)
        edit_win.title("تعديل يدوي")
        
        text_edit = tk.Text(edit_win, wrap=tk.WORD, font=('Arial', 11))
        text_edit.pack(fill=tk.BOTH, expand=True)
        
        current_text = self.merged_text[self.current_para] if self.merged_text[self.current_para] else ""
        text_edit.insert(tk.END, self.format_arabic(current_text))
        
        def save_and_close():
            self.merged_text[self.current_para] = text_edit.get(1.0, tk.END).strip()
            self.choices_history.append((self.current_para, "manual"))
            edit_win.destroy()
            self.next_paragraph()
        
        ttk.Button(edit_win, text="حفظ", command=save_and_close).pack()
    
    def skip_para(self):
        """تخطي الفقرة الحالية"""
        self.choices_history.append((self.current_para, "skip"))
        self.next_paragraph()
    
    def next_paragraph(self):
        """الانتقال إلى الفقرة التالية"""
        self.current_para += 1
        if self.current_para < self.total_paras:
            self.show_paragraph(self.current_para)
            self.update_progress()
        else:
            messagebox.showinfo("انتهاء", "تم معالجة جميع الفقرات")
    
    def update_progress(self):
        """تحديث شريط التقدم"""
        progress = (self.current_para / self.total_paras) * 100
        self.progress['value'] = progress
        self.status.config(text=f"فقرة {self.current_para+1} من {self.total_paras} - {progress:.1f}%")
    
    def learn_choice(self):
        """تعلم التفضيلات للمستقبل"""
        para_text = self.merged_text[self.current_para]
        if not para_text:
            return
            
        # تحليل النص لتعلم القواعد
        key = self.create_text_key(para_text)
        self.prefs['auto_rules'][key] = {
            'preferred': 'abbyy' if self.text_abbyy.get(1.0, tk.END).strip() == para_text else 'iris',
            'count': self.prefs['auto_rules'].get(key, {}).get('count', 0) + 1
        }
        
        self.save_preferences()
        messagebox.showinfo("تم", "تم حفظ التفضيل لاستخدامه في المستقبل")
    
    def create_text_key(self, text):
        """إنشاء مفتاح تعريف للنص"""
        arabic_chars = sum(1 for c in text if '\u0600' <= c <= '\u06FF')
        length = len(text)
        return f"{arabic_chars}_{length}"
    
    def save_result(self):
        """حفظ المستند المدمج"""
        if not hasattr(self, 'doc_abbyy'):
            messagebox.showerror("خطأ", "لم يتم تحميل أي ملفات بعد")
            return
            
        output_path = filedialog.asksaveasfilename(defaultextension=".docx", filetypes=[("Word Files", "*.docx")])
        if not output_path:
            return
            
        try:
            output_doc = Document()
            
            for i, text in enumerate(self.merged_text):
                if text.strip():  # تجاهل الفقرات الفارغة
                    output_doc.add_paragraph(text)
            
            output_doc.save(output_path)
            messagebox.showinfo("تم", f"تم حفظ الملف بنجاح في:\n{output_path}")
            
            # حفظ تاريخ الاختيارات
            self.prefs['last_choices'] = self.choices_history
            self.save_preferences()
        except Exception as e:
            messagebox.showerror("خطأ", f"فشل حفظ الملف: {str(e)}")

if __name__ == "__main__":
    root = tk.Tk()
    app = OCRMergerApp(root)
    root.mainloop()