# escape=`
# Builder image: pinned Windows env to build a HybridCRT-patched GraalVM. Canonical for CI + local.
# All version-bearing inputs arrive as build-args from versions.yaml (read by the workflow).
ARG BASE_DIGEST
FROM mcr.microsoft.com/dotnet/framework/runtime@${BASE_DIGEST}
SHELL ["powershell", "-NoLogo", "-ExecutionPolicy", "Bypass", "-Command", "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue';"]

# Long paths (registry now; git core.longpaths after git is installed) — needed for deep mx build trees.
RUN New-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -Name LongPathsEnabled -Value 1 -PropertyType DWORD -Force | Out-Null

# Git via MinGit (Server Core has no winget).
ARG MINGIT_URL=https://github.com/git-for-windows/git/releases/download/v2.47.1.windows.1/MinGit-2.47.1-64-bit.zip
RUN Invoke-WebRequest $env:MINGIT_URL -OutFile C:\mingit.zip; `
    Expand-Archive C:\mingit.zip -DestinationPath C:\mingit; Remove-Item C:\mingit.zip; `
    [Environment]::SetEnvironmentVariable('PATH', 'C:\mingit\cmd;' + [Environment]::GetEnvironmentVariable('PATH','Machine'), 'Machine')
RUN git config --system core.longpaths true

# uv + Python 3.12 (mx needs a real Python; MX_PYTHON set after install).
RUN Invoke-WebRequest https://astral.sh/uv/install.ps1 -OutFile C:\uv.ps1; & C:\uv.ps1; Remove-Item C:\uv.ps1; `
    [Environment]::SetEnvironmentVariable('PATH', $env:USERPROFILE + '\.local\bin;' + [Environment]::GetEnvironmentVariable('PATH','Machine'), 'Machine')
RUN uv python install 3.12; `
    [Environment]::SetEnvironmentVariable('MX_PYTHON', (uv python find 3.12), 'Machine'); `
    [Environment]::SetEnvironmentVariable('PYTHONIOENCODING', 'utf-8', 'Machine')

# MSVC Build Tools: latest VC tools + one Windows SDK. The toolset is recorded in versions.yaml and
# VALIDATED by build.py (installed _MSC_FULL_VER must equal msvc.toolset), not installer-pinned:
# there is no stable per-toolset component id, and the GHCR-cached image freezes the toolset anyway.
ARG MSVC_TOOLSET=""
RUN $a = @('--quiet','--wait','--norestart','--nocache', `
      '--add','Microsoft.VisualStudio.Component.VC.Tools.x86.x64', `
      '--add','Microsoft.VisualStudio.Component.Windows11SDK.22621'); `
    Invoke-WebRequest https://aka.ms/vs/17/release/vs_buildtools.exe -OutFile C:\vs.exe; `
    $p = Start-Process C:\vs.exe -Wait -PassThru -ArgumentList $a; `
    if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) { throw ('vs_buildtools exit ' + $p.ExitCode) }; `
    Remove-Item C:\vs.exe

# mx @ pinned commit.
ARG MX_REF
RUN git clone https://github.com/graalvm/mx.git C:\mx; git -C C:\mx checkout $env:MX_REF; `
    [Environment]::SetEnvironmentVariable('PATH', 'C:\mx;' + [Environment]::GetEnvironmentVariable('PATH','Machine'), 'Machine')

# labsjdk boot JDK by pinned URL + sha256 (never `mx fetch-jdk` floating).
ARG LABSJDK_URL
ARG LABSJDK_SHA256
RUN Invoke-WebRequest $env:LABSJDK_URL -OutFile C:\labsjdk.tar.gz; `
    $h = (Get-FileHash C:\labsjdk.tar.gz -Algorithm SHA256).Hash; `
    if ($h -ne ($env:LABSJDK_SHA256).ToUpper()) { throw ('labsjdk sha256 mismatch: ' + $h + ' != ' + $env:LABSJDK_SHA256) }; `
    New-Item -ItemType Directory C:\jdks | Out-Null; tar -xf C:\labsjdk.tar.gz -C C:\jdks; Remove-Item C:\labsjdk.tar.gz; `
    $d = (Get-ChildItem C:\jdks -Directory | Select-Object -First 1).FullName; `
    [Environment]::SetEnvironmentVariable('JAVA_HOME', $d, 'Machine')

WORKDIR C:\src
