<#
.SYNOPSIS
  在 Windows 11 家庭版 / 專業版啟用（或撤銷）SeLockMemoryPrivilege（鎖定記憶體頁 / Large Pages）。
  使用方式：以「系統管理員身分」開啟 PowerShell 執行本腳本，完成後「登出再重新登入」或「重開機」生效。
#>
param(
    [string]$Account = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name,
    [switch]$Revoke,
    [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"

$csharp = @"
using System;
using System.Runtime.InteropServices;
using System.Security.Principal;

public static class LsaPrivilegeHelper {
    [StructLayout(LayoutKind.Sequential)]
    struct LSA_OBJECT_ATTRIBUTES {
        public int Length;
        public IntPtr RootDirectory;
        public IntPtr ObjectName;
        public uint Attributes;
        public IntPtr SecurityDescriptor;
        public IntPtr SecurityQualityOfService;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct LSA_UNICODE_STRING {
        public ushort Length;
        public ushort MaximumLength;
        public IntPtr Buffer;
    }

    [DllImport("advapi32.dll", SetLastError = true)]
    static extern uint LsaOpenPolicy(IntPtr SystemName, ref LSA_OBJECT_ATTRIBUTES ObjectAttributes, uint DesiredAccess, out IntPtr PolicyHandle);

    [DllImport("advapi32.dll", SetLastError = true)]
    static extern uint LsaAddAccountRights(IntPtr PolicyHandle, byte[] AccountSid, LSA_UNICODE_STRING[] UserRights, uint CountOfRights);

    [DllImport("advapi32.dll", SetLastError = true)]
    static extern uint LsaRemoveAccountRights(IntPtr PolicyHandle, byte[] AccountSid, [MarshalAs(UnmanagedType.Bool)] bool AllRights, LSA_UNICODE_STRING[] UserRights, uint CountOfRights);

    [DllImport("advapi32.dll")]
    static extern uint LsaClose(IntPtr ObjectHandle);

    [DllImport("advapi32.dll")]
    static extern uint LsaNtStatusToWinError(uint status);

    public static uint SetPrivilege(string accountName, string privilegeName, bool revoke) {
        var nt = new NTAccount(accountName);
        var sid = (SecurityIdentifier)nt.Translate(typeof(SecurityIdentifier));
        byte[] sidBytes = new byte[sid.BinaryLength];
        sid.GetBinaryForm(sidBytes, 0);

        var attr = new LSA_OBJECT_ATTRIBUTES();
        attr.Length = Marshal.SizeOf(typeof(LSA_OBJECT_ATTRIBUTES));
        IntPtr policy;
        // POLICY_CREATE_ACCOUNT (0x10) | POLICY_LOOKUP_NAMES (0x800)
        uint status = LsaOpenPolicy(IntPtr.Zero, ref attr, 0x00000810, out policy);
        if (status != 0) return LsaNtStatusToWinError(status);

        try {
            var ustr = new LSA_UNICODE_STRING();
            ustr.Buffer = Marshal.StringToHGlobalUni(privilegeName);
            ustr.Length = (ushort)(privilegeName.Length * 2);
            ustr.MaximumLength = (ushort)((privilegeName.Length + 1) * 2);
            try {
                var arr = new[] { ustr };
                status = revoke
                    ? LsaRemoveAccountRights(policy, sidBytes, false, arr, 1)
                    : LsaAddAccountRights(policy, sidBytes, arr, 1);
                return status == 0 ? 0 : LsaNtStatusToWinError(status);
            } finally {
                Marshal.FreeHGlobal(ustr.Buffer);
            }
        } finally {
            LsaClose(policy);
        }
    }
}
"@

Add-Type -TypeDefinition $csharp -Language CSharp

if ($CheckOnly) {
    Write-Output "Syntax & C# P/Invoke compile OK. Target account: $Account"
    whoami /priv | Select-String "SeLockMemoryPrivilege"
    exit 0
}

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Error "請先用「以系統管理員身分執行 (Run as Administrator)」開啟 PowerShell 再執行此腳本！"
    exit 1
}

$action = if ($Revoke) { "撤銷" } else { "授予" }
Write-Output "正在為帳號 [$Account] $action SeLockMemoryPrivilege..."
$err = [LsaPrivilegeHelper]::SetPrivilege($Account, "SeLockMemoryPrivilege", [bool]$Revoke)

if ($err -eq 0) {
    Write-Output "成功！已為 [$Account] $action SeLockMemoryPrivilege（鎖定記憶體頁）。"
    Write-Output "請「登出並重新登入 Windows」（或重新開機）使權限生效，之後可執行 whoami /priv 驗證。"
} else {
    Write-Error "操作失敗，Win32 錯誤碼：$err"
    exit $err
}
