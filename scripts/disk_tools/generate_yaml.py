import os

with open('packages.txt') as f:
    packages = f.read().splitlines()

for package in packages:
    app_id = 'org.' + package.replace('-', '.')
    app_name = package.replace('-', ' ').title()
    yaml_filename = app_id + '.yaml'
    with open(yaml_filename, 'w') as yaml_file:
        yaml_file.write(f'''\
id: {app_id}
runtime: org.freedesktop.Platform
runtime-version: 20.08
sdk: org.freedesktop.Sdk
command: {package}
finish-args:
  - --share=ipc
  - --socket=x11
  - --socket=wayland
  - --socket=pulseaudio
  - --filesystem=xdg-run/dconf
  - --filesystem=~/.config/dconf:ro
app-name: {app_name}
''')
    print(f'Generated YAML file for {package}: {yaml_filename}')
