import os

# specify the directory containing the YAML files
yaml_dir = '/home/xorthomson/Desktop/backup/'

# get a list of all the YAML files in the directory
yaml_files = [os.path.join(yaml_dir, f) for f in os.listdir(yaml_dir) if f.endswith('.yaml')]

# loop through the YAML files and run flatpak-builder for each one
for yaml_file in yaml_files:
    #cmd = f'flatpak-builder --user --force-clean --user-runtime=org.gnome.Platform/x86_64/40 build-dir {yaml_file} $(cat packages.txt)'
    #cmd = f'flatpak-builder --user --force-clean --install-dir=./packages build-dir {yaml_file} $(cat packages.txt)'
    cmd = f'flatpak-builder --user --force-clean --install --install-deps-from=flathub build-dir {yaml_file}'
    os.system(cmd)
