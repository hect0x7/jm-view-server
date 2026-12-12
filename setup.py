from setuptools import setup, find_packages

with open("README.md", encoding='utf-8') as f:
    long_description = f.read()

version = None
with open('./src/jm_view_server/__init__.py', encoding='utf-8') as f:
    for line in f:
        if '__version__' in line:
            version = line[line.index("'") + 1: line.rindex("'")]
            break

if version is None:
    print('Set version first!')
    exit(1)

# Resolve README images and section links against the matching GitHub release.
image_base = f'https://raw.githubusercontent.com/hect0x7/jm-view-server/v{version}/images/'
readme_url = f'https://github.com/hect0x7/jm-view-server/blob/v{version}/README.md'
long_description = long_description.replace('](images/', '](' + image_base).replace('src="images/', 'src="' + image_base)
long_description = long_description.replace('](#', '](' + readme_url + '#')

setup(
    name='jm-view-server',
    version=version,
    description='jm-view-server, a local web server (also usable as a jmcomic plugin) for viewing comics in a web browser.',
    long_description_content_type="text/markdown",
    long_description=long_description,
    url='https://github.com/hect0x7/jm-view-server',
    author='hect0x7',
    author_email='93357912+hect0x7@users.noreply.github.com',
    packages=find_packages("src"),
    package_dir={"": "src"},
    python_requires=">=3.7",
    install_requires=[
        'jmcomic',
        'flask',
        'psutil',
        'cryptography',
        'Pillow',
        "pylnk3>=0.4.2; sys_platform == 'win32'",
        'Send2Trash>=1.8.3,<2',
    ],
    keywords=['python', 'jmcomic', 'jm-view-server', '18comic', '禁漫天堂', 'NSFW'],
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "Programming Language :: Python :: 3.7",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Operating System :: MacOS",
        "Operating System :: POSIX :: Linux",
        "Operating System :: Microsoft :: Windows",
    ],
    entry_points={
        'console_scripts': [
            'jms = jm_view_server.cli:main',
        ],
    },
    package_data={
        "jm_view_server": [
            "static/**",
            "templates/**",
        ],
    }
)
