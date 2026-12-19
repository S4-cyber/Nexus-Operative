$ProcessOutputDrainTimeoutMilliseconds = 10000
$ProcessTreeShutdownTimeoutMilliseconds = 10000

if (-not ('Nexus.WindowsProcessJob' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Runtime.InteropServices;

namespace Nexus {
    public sealed class WindowsProcessJob : IDisposable {
        const int JobObjectBasicAccountingInformation = 1;
        const int JobObjectBasicProcessIdList = 3;
        const int JobObjectExtendedLimitInformation = 9;
        const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000;
        const uint PROCESS_TERMINATE = 0x0001;
        const uint PROCESS_QUERY_LIMITED_INFORMATION = 0x1000;
        const uint SYNCHRONIZE = 0x00100000;
        const uint WAIT_OBJECT_0 = 0;
        const int MaximumSimultaneousMembers = 256;
        const int MaximumCumulativeMembers = 1024;

        [StructLayout(LayoutKind.Sequential)]
        struct JOBOBJECT_BASIC_LIMIT_INFORMATION {
            public long PerProcessUserTimeLimit;
            public long PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize;
            public UIntPtr MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass;
            public uint SchedulingClass;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct IO_COUNTERS {
            public ulong ReadOperationCount;
            public ulong WriteOperationCount;
            public ulong OtherOperationCount;
            public ulong ReadTransferCount;
            public ulong WriteTransferCount;
            public ulong OtherTransferCount;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION {
            public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
            public IO_COUNTERS IoInfo;
            public UIntPtr ProcessMemoryLimit;
            public UIntPtr JobMemoryLimit;
            public UIntPtr PeakProcessMemoryUsed;
            public UIntPtr PeakJobMemoryUsed;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct JOBOBJECT_BASIC_ACCOUNTING_INFORMATION {
            public long TotalUserTime;
            public long TotalKernelTime;
            public long ThisPeriodTotalUserTime;
            public long ThisPeriodTotalKernelTime;
            public uint TotalPageFaultCount;
            public uint TotalProcesses;
            public uint ActiveProcesses;
            public uint TotalTerminatedProcesses;
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern IntPtr CreateJobObject(IntPtr attributes, string name);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool SetInformationJobObject(IntPtr job, int infoClass,
            ref JOBOBJECT_EXTENDED_LIMIT_INFORMATION info, uint length);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool QueryInformationJobObject(IntPtr job, int infoClass,
            IntPtr info, uint length, out uint returnedLength);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern IntPtr OpenProcess(uint access, bool inheritHandle, uint processId);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool IsProcessInJob(IntPtr process, IntPtr job, out bool result);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool TerminateProcess(IntPtr process, uint exitCode);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern uint WaitForSingleObject(IntPtr handle, uint milliseconds);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool CloseHandle(IntPtr handle);

        IntPtr job;
        bool disposed;

        public WindowsProcessJob() {
            job = CreateJobObject(IntPtr.Zero, null);
            if (job == IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error());
            try {
                var limits = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
                limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
                if (!SetInformationJobObject(job, JobObjectExtendedLimitInformation,
                    ref limits, (uint)Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION))))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
            } catch {
                CloseHandle(job);
                job = IntPtr.Zero;
                throw;
            }
        }

        public void Assign(IntPtr processHandle) {
            ThrowIfDisposed();
            if (!AssignProcessToJobObject(job, processHandle))
                throw new Win32Exception(Marshal.GetLastWin32Error());
        }

        uint[] SnapshotProcessIds() {
            int bytes = 8 + IntPtr.Size * MaximumSimultaneousMembers;
            IntPtr buffer = Marshal.AllocHGlobal(bytes);
            try {
                for (int index = 0; index < bytes; index++) Marshal.WriteByte(buffer, index, 0);
                uint returned;
                if (!QueryInformationJobObject(job, JobObjectBasicProcessIdList,
                    buffer, (uint)bytes, out returned))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                uint assigned = (uint)Marshal.ReadInt32(buffer, 0);
                uint count = (uint)Marshal.ReadInt32(buffer, 4);
                if (assigned > MaximumSimultaneousMembers || count > MaximumSimultaneousMembers)
                    throw new InvalidOperationException("Installer smoke job member limit exceeded");
                var result = new uint[count];
                for (int index = 0; index < count; index++) {
                    long raw = IntPtr.Size == 8
                        ? Marshal.ReadInt64(buffer, 8 + index * IntPtr.Size)
                        : Marshal.ReadInt32(buffer, 8 + index * IntPtr.Size);
                    if (raw <= 0 || raw > UInt32.MaxValue)
                        throw new InvalidOperationException("Installer smoke job returned an invalid process identifier");
                    result[index] = (uint)raw;
                }
                return result;
            } finally { Marshal.FreeHGlobal(buffer); }
        }

        uint ActiveProcesses() {
            int bytes = Marshal.SizeOf(typeof(JOBOBJECT_BASIC_ACCOUNTING_INFORMATION));
            IntPtr buffer = Marshal.AllocHGlobal(bytes);
            try {
                uint returned;
                if (!QueryInformationJobObject(job, JobObjectBasicAccountingInformation,
                    buffer, (uint)bytes, out returned))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                var info = (JOBOBJECT_BASIC_ACCOUNTING_INFORMATION)Marshal.PtrToStructure(
                    buffer, typeof(JOBOBJECT_BASIC_ACCOUNTING_INFORMATION));
                return info.ActiveProcesses;
            } finally { Marshal.FreeHGlobal(buffer); }
        }

        static int RemainingMilliseconds(long deadline) {
            long remaining = deadline - Environment.TickCount64;
            if (remaining <= 0) return 0;
            return remaining > Int32.MaxValue ? Int32.MaxValue : (int)remaining;
        }

        public void TerminateAndWait(int timeoutMilliseconds) {
            ThrowIfDisposed();
            if (timeoutMilliseconds < 1 || timeoutMilliseconds > 10000)
                throw new ArgumentOutOfRangeException("timeoutMilliseconds");
            long deadline = Environment.TickCount64 + timeoutMilliseconds;
            int cumulativeMembers = 0;
            while (true) {
                uint[] processIds = SnapshotProcessIds();
                if (processIds.Length == 0 && ActiveProcesses() == 0) {
                    if (RemainingMilliseconds(deadline) == 0)
                        throw new TimeoutException("Installer smoke process tree shutdown exceeded the fixed bound");
                    return;
                }
                var handles = new List<IntPtr>();
                try {
                    foreach (uint processId in processIds) {
                        IntPtr process = OpenProcess(PROCESS_TERMINATE | SYNCHRONIZE |
                            PROCESS_QUERY_LIMITED_INFORMATION, false, processId);
                        if (process == IntPtr.Zero) {
                            if (RemainingMilliseconds(deadline) == 0)
                                throw new TimeoutException("Installer smoke process tree shutdown exceeded the fixed bound");
                            continue;
                        }
                        bool inJob;
                        if (!IsProcessInJob(process, job, out inJob)) {
                            int error = Marshal.GetLastWin32Error();
                            CloseHandle(process);
                            throw new Win32Exception(error);
                        }
                        if (!inJob) { CloseHandle(process); continue; }
                        cumulativeMembers++;
                        if (cumulativeMembers > MaximumCumulativeMembers) {
                            CloseHandle(process);
                            throw new InvalidOperationException("Installer smoke cumulative job member limit exceeded");
                        }
                        handles.Add(process);
                    }
                    foreach (IntPtr process in handles) {
                        if (!TerminateProcess(process, 1)) {
                            int error = Marshal.GetLastWin32Error();
                            if (WaitForSingleObject(process, 0) != WAIT_OBJECT_0)
                                throw new Win32Exception(error);
                        }
                    }
                    foreach (IntPtr process in handles) {
                        int remaining = RemainingMilliseconds(deadline);
                        if (remaining == 0 || WaitForSingleObject(process, (uint)remaining) != WAIT_OBJECT_0)
                            throw new TimeoutException("Installer smoke process tree shutdown exceeded the fixed bound");
                    }
                } finally {
                    Exception closeFailure = null;
                    foreach (IntPtr process in handles) {
                        if (!CloseHandle(process) && closeFailure == null)
                            closeFailure = new Win32Exception(Marshal.GetLastWin32Error());
                    }
                    if (closeFailure != null) throw closeFailure;
                }
                if (RemainingMilliseconds(deadline) == 0)
                    throw new TimeoutException("Installer smoke process tree shutdown exceeded the fixed bound");
            }
        }

        void ThrowIfDisposed() {
            if (disposed || job == IntPtr.Zero) throw new ObjectDisposedException("WindowsProcessJob");
        }
        public void Dispose() {
            if (disposed) return;
            disposed = true;
            IntPtr handle = job;
            job = IntPtr.Zero;
            if (handle != IntPtr.Zero && !CloseHandle(handle))
                throw new Win32Exception(Marshal.GetLastWin32Error());
            GC.SuppressFinalize(this);
        }
        ~WindowsProcessJob() { if (job != IntPtr.Zero) CloseHandle(job); }
    }
}
'@
}

function Stop-BoundedProcess([System.Diagnostics.Process]$Process) {
    if ($null -eq $Process) { return }
    try { if ($Process.HasExited) { return } } catch { return }
    try { $Process.Kill($true) } catch { try { $Process.Kill() } catch {} }
    if (!$Process.WaitForExit(10000)) { throw 'Installer smoke child tree did not stop' }
}

function Invoke-BoundedProcess(
    [string]$FilePath,
    [string[]]$Arguments,
    [string]$Label,
    [int]$TimeoutSeconds
) {
    if ($TimeoutSeconds -lt 1 -or $TimeoutSeconds -gt 300) {
        throw 'Installer smoke phase timeout is outside the fixed bound'
    }
    Write-Phase $Label 'started' $TimeoutSeconds
    $start = [System.Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $FilePath
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    foreach ($argument in $Arguments) { [void]$start.ArgumentList.Add($argument) }
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $start
    $job = [Nexus.WindowsProcessJob]::new()
    $terminalRecorded = $false
    $treeStopped = $false
    try {
        if (!$process.Start()) { throw "Installer smoke phase failed to start: $Label" }
        # Assignment is immediate after Process.Start. Creation is not suspended,
        # so a pre-assignment escape remains outside this bounded claim.
        $job.Assign([IntPtr]$process.Handle)
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        if (!$process.WaitForExit($TimeoutSeconds * 1000)) {
            Write-Phase $Label 'timed_out' $TimeoutSeconds
            $terminalRecorded = $true
            throw "Installer smoke phase timed out: $Label"
        }
        $job.TerminateAndWait($ProcessTreeShutdownTimeoutMilliseconds)
        $treeStopped = $true
        $drainTask = [System.Threading.Tasks.Task]::WhenAll(
            [System.Threading.Tasks.Task[]]@($stdoutTask, $stderrTask)
        )
        if (!$drainTask.Wait($ProcessOutputDrainTimeoutMilliseconds)) {
            throw "Installer smoke phase output streams did not close within the fixed bound: $Label"
        }
        $stdout = $stdoutTask.Result
        $stderr = $stderrTask.Result
        if ($stdout.Length -gt 0) { Write-Host $stdout.TrimEnd() }
        if ($stderr.Length -gt 0) { Write-Error $stderr.TrimEnd() -ErrorAction Continue }
        if ($process.ExitCode -ne 0) {
            Write-Phase $Label 'failed' $TimeoutSeconds
            $terminalRecorded = $true
            throw "Installer smoke phase failed ($($process.ExitCode)): $Label"
        }
        Write-Phase $Label 'completed' $TimeoutSeconds
        $terminalRecorded = $true
    } catch {
        if (!$terminalRecorded) { Write-Phase $Label 'failed' $TimeoutSeconds }
        throw
    } finally {
        try { Stop-BoundedProcess $process }
        finally {
            try { if (!$treeStopped) { $job.TerminateAndWait($ProcessTreeShutdownTimeoutMilliseconds) } }
            finally {
                try { $job.Dispose() }
                finally {
                    try { $process.StandardOutput.Close() } catch {}
                    try { $process.StandardError.Close() } catch {}
                    $process.Dispose()
                }
            }
        }
    }
}
