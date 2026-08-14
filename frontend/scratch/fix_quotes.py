import glob

files = [
    r"d:\lead gen\frontend\src\pages\Pricing.jsx",
    r"d:\lead gen\frontend\src\pages\Deliverability.jsx",
    r"d:\lead gen\frontend\src\components\ui\PasswordInput.jsx",
    r"d:\lead gen\frontend\src\components\ui\Card.jsx"
]

for file_path in files:
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Replace escaped single quotes with actual single quotes
        content = content.replace(r"\'", "'")
        
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"Fixed {file_path}")
    except Exception as e:
        print(f"Error processing {file_path}: {e}")
