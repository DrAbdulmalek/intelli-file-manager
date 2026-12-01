import os
from docx import Document
from collections import defaultdict
import re

def count_words(doc):
    """Count the number of words in a DOCX document as a simple quality metric."""
    return sum(len(paragraph.text.split()) for paragraph in doc.paragraphs)

def get_base_filename(filename):
    """Extract the base filename to identify duplicates (e.g., 'part1' from 'part1_v2.docx')."""
    # Remove extensions and version suffixes like _v2, _copy, etc.
    name = os.path.splitext(filename)[0]
    name = re.sub(r'(_v\d+|_copy\d*)$', '', name, flags=re.IGNORECASE)
    return name

def merge_docx_files(folder_path, output_filename):
    """Merge all unique DOCX files in the folder, selecting the best version of duplicates."""
    # Initialize the output document
    merged_doc = Document()
    
    # Dictionary to group files by their base name
    file_groups = defaultdict(list)
    
    # Get all DOCX files in the folder
    for filename in os.listdir(folder_path):
        if filename.endswith('.docx') and filename != output_filename:
            file_groups[get_base_filename(filename)].append(filename)
    
    # Process each group of files
    for base_name, files in file_groups.items():
        if len(files) == 1:
            # No duplicates, add directly
            best_file = files[0]
        else:
            # Select the best file based on word count (or other criteria)
            best_file = max(
                files,
                key=lambda f: count_words(Document(os.path.join(folder_path, f))),
                default=files[0]
            )
        
        # Add a header for the section
        merged_doc.add_heading(f"Section: {base_name}", level=1)
        
        # Read the best file and copy its content
        doc = Document(os.path.join(folder_path, best_file))
        for element in doc.element.body:
            merged_doc.element.body.append(element)
        
        # Add a page break after each section
        merged_doc.add_page_break()
    
    # Save the merged document
    merged_doc.save(os.path.join(folder_path, output_filename))
    print(f"Merged document saved as: {output_filename}")

if __name__ == "__main__":
    folder_path = "principle of surgery arabic"
    output_filename = "merged_principles_of_surgery.docx"
    merge_docx_files(folder_path, output_filename)