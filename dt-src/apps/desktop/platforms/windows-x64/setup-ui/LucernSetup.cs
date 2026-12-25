using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Microsoft.Win32;

namespace Lucern.Setup
{
    [ComImport]
    [Guid("00021401-0000-0000-C000-000000000046")]
    internal class ShellLinkCoClass { }

    [ComImport]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    [Guid("000214F9-0000-0000-C000-000000000046")]
    internal interface IShellLinkW
    {
        void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszFile, int cchMaxPath, IntPtr pfd, int fFlags);
        void GetIDList(out IntPtr ppidl);
        void SetIDList(IntPtr pidl);
        void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszName, int cchMaxName);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string pszName);
        void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszDir, int cchMaxPath);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string pszDir);
        void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszArgs, int cchMaxPath);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string pszArgs);
        void GetHotkey(out short pwHotkey);
        void SetHotkey(short wHotkey);
        void GetShowCmd(out int piShowCmd);
        void SetShowCmd(int iShowCmd);
        void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszIconPath, int cchIconPath, out int piIcon);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string pszIconPath, int iIcon);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string pszPathRel, int dwReserved);
        void Resolve(IntPtr hwnd, int fFlags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string pszFile);
    }

    internal static class NativeMethods
    {
        public const uint GENERIC_WRITE = 0x40000000;
        public const uint OPEN_EXISTING = 3;
        public static readonly IntPtr INVALID_HANDLE_VALUE = new IntPtr(-1);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        public static extern IntPtr CreateFileW(
            string lpFileName,
            uint dwDesiredAccess,
            uint dwShareMode,
            IntPtr lpSecurityAttributes,
            uint dwCreationDisposition,
            uint dwFlagsAndAttributes,
            IntPtr hTemplateFile);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        public static extern bool CloseHandle(IntPtr hObject);

        public const uint SHCNE_ASSOCCHANGED = 0x08000000;
        public const uint SHCNF_IDLIST = 0x0000;

        [DllImport("shell32.dll", SetLastError = false)]
        public static extern void SHChangeNotify(uint wEventId, uint uFlags, IntPtr dwItem1, IntPtr dwItem2);
    }

    internal sealed class SubStream : Stream
    {
        private readonly Stream _inner;
        private readonly long _baseOffset;
        private readonly long _length;
        private long _position;

        public SubStream(Stream inner, long baseOffset, long length)
        {
            _inner = inner;
            _baseOffset = baseOffset;
            _length = length;
            _position = 0;
            _inner.Seek(_baseOffset, SeekOrigin.Begin);
        }

        public override bool CanRead { get { return true; } }
        public override bool CanSeek { get { return true; } }
        public override bool CanWrite { get { return false; } }
        public override long Length { get { return _length; } }

        public override long Position
        {
            get { return _position; }
            set { Seek(value, SeekOrigin.Begin); }
        }

        public override void Flush() { }

        public override int Read(byte[] buffer, int offset, int count)
        {
            long remaining = _length - _position;
            if (remaining <= 0) return 0;
            if (count > remaining) count = (int)remaining;
            if (_inner.Position != _baseOffset + _position)
                _inner.Seek(_baseOffset + _position, SeekOrigin.Begin);
            int n = _inner.Read(buffer, offset, count);
            _position += n;
            return n;
        }

        public override long Seek(long offset, SeekOrigin origin)
        {
            long target;
            if (origin == SeekOrigin.Begin) target = offset;
            else if (origin == SeekOrigin.Current) target = _position + offset;
            else target = _length + offset;
            if (target < 0) target = 0;
            if (target > _length) target = _length;
            _position = target;
            _inner.Seek(_baseOffset + _position, SeekOrigin.Begin);
            return _position;
        }

        public override void SetLength(long value) { throw new NotSupportedException(); }
        public override void Write(byte[] buffer, int offset, int count) { throw new NotSupportedException(); }
    }

    // Pure-C# 5.0 streaming raw LZMA2 decoder (zero external runtime dependencies).
    // Decodes raw LZMA2 streams produced by Python stdlib lzma (FORMAT_RAW + FILTER_LZMA2).
    internal sealed class Lzma2DecoderStream : Stream
    {
        private const uint TopValue = 1u << 24;
        private const int BitModelTotal = 2048;
        private const int NumMoveBits = 5;
        private const int NumStates = 12;
        private const int NumPosStatesMax = 16;

        private readonly Stream _inner;
        private readonly byte[] _window;
        private readonly int _windowSize;
        private int _windowPos;
        private bool _windowFull;
        private ulong _totalPos;

        private bool _dicResetNeeded = true;
        private bool _stateResetNeeded = true;
        private bool _propsSet;
        private bool _eof;

        private int _lc;
        private int _lp;
        private int _pb;
        private ulong _lpMask;
        private ulong _pbMask;

        private int _state;
        private uint _rep0;
        private uint _rep1;
        private uint _rep2;
        private uint _rep3;

        private readonly ushort[] _isMatch = new ushort[NumStates << 4];
        private readonly ushort[] _isRep = new ushort[NumStates];
        private readonly ushort[] _isRepG0 = new ushort[NumStates];
        private readonly ushort[] _isRepG1 = new ushort[NumStates];
        private readonly ushort[] _isRepG2 = new ushort[NumStates];
        private readonly ushort[] _isRep0Long = new ushort[NumStates << 4];
        private readonly ushort[] _posSlotProbs = new ushort[4 << 6];
        private readonly ushort[] _posDecoders = new ushort[114];
        private readonly ushort[] _posAlignProbs = new ushort[16];

        private ushort _lenChoice;
        private ushort _lenChoice2;
        private readonly ushort[] _lenLow = new ushort[NumPosStatesMax << 3];
        private readonly ushort[] _lenMid = new ushort[NumPosStatesMax << 3];
        private readonly ushort[] _lenHigh = new ushort[256];

        private ushort _repLenChoice;
        private ushort _repLenChoice2;
        private readonly ushort[] _repLenLow = new ushort[NumPosStatesMax << 3];
        private readonly ushort[] _repLenMid = new ushort[NumPosStatesMax << 3];
        private readonly ushort[] _repLenHigh = new ushort[256];

        private ushort[] _litProbs = new ushort[0];

        private readonly byte[] _compBuf = new byte[65536];
        private int _rcPos;
        private int _rcLimit;
        private uint _rcRange;
        private uint _rcCode;

        private byte[] _outChunkBuf = new byte[65536];
        private int _outChunkPos;
        private int _outChunkLen;

        public Lzma2DecoderStream(Stream inner, int dictSize)
        {
            if (inner == null) throw new ArgumentNullException("inner");
            if (dictSize < 4096 || dictSize > 128 * 1024 * 1024)
                throw new InvalidDataException("Invalid LZMA2 dictionary size: " + dictSize);
            _inner = inner;
            _windowSize = dictSize;
            _window = new byte[dictSize];
        }

        public override bool CanRead { get { return true; } }
        public override bool CanSeek { get { return false; } }
        public override bool CanWrite { get { return false; } }
        public override long Length { get { throw new NotSupportedException(); } }
        public override long Position
        {
            get { throw new NotSupportedException(); }
            set { throw new NotSupportedException(); }
        }
        public override void Flush() { }
        public override long Seek(long offset, SeekOrigin origin) { throw new NotSupportedException(); }
        public override void SetLength(long value) { throw new NotSupportedException(); }
        public override void Write(byte[] buffer, int offset, int count) { throw new NotSupportedException(); }

        private static void FillProbs(ushort[] arr)
        {
            for (int i = 0; i < arr.Length; i++) arr[i] = 1024;
        }

        private void ResetState()
        {
            _state = 0;
            _rep0 = 0;
            _rep1 = 0;
            _rep2 = 0;
            _rep3 = 0;
            FillProbs(_isMatch);
            FillProbs(_isRep);
            FillProbs(_isRepG0);
            FillProbs(_isRepG1);
            FillProbs(_isRepG2);
            FillProbs(_isRep0Long);
            FillProbs(_posSlotProbs);
            FillProbs(_posDecoders);
            FillProbs(_posAlignProbs);
            _lenChoice = 1024;
            _lenChoice2 = 1024;
            FillProbs(_lenLow);
            FillProbs(_lenMid);
            FillProbs(_lenHigh);
            _repLenChoice = 1024;
            _repLenChoice2 = 1024;
            FillProbs(_repLenLow);
            FillProbs(_repLenMid);
            FillProbs(_repLenHigh);
            FillProbs(_litProbs);
            _stateResetNeeded = false;
        }

        private void ReadExact(byte[] dst, int offset, int count)
        {
            int done = 0;
            while (done < count)
            {
                int n = _inner.Read(dst, offset + done, count - done);
                if (n <= 0) throw new EndOfStreamException("Unexpected EOF in LZMA2 stream");
                done += n;
            }
        }

        private byte GetWindowByte(uint dist)
        {
            int idx = _windowPos - (int)dist - 1;
            if (idx < 0) idx += _windowSize;
            return _window[idx];
        }

        private uint DecodeBit(ushort[] probs, int index)
        {
            uint prob = probs[index];
            uint bound = (_rcRange >> 11) * prob;
            if (_rcCode < bound)
            {
                _rcRange = bound;
                probs[index] = (ushort)(prob + ((uint)(BitModelTotal - prob) >> NumMoveBits));
                if (_rcRange < TopValue)
                {
                    if (_rcPos >= _rcLimit) throw new InvalidDataException("Truncated LZMA range stream");
                    _rcRange <<= 8;
                    _rcCode = (_rcCode << 8) | _compBuf[_rcPos++];
                }
                return 0u;
            }
            else
            {
                _rcRange -= bound;
                _rcCode -= bound;
                probs[index] = (ushort)(prob - (prob >> NumMoveBits));
                if (_rcRange < TopValue)
                {
                    if (_rcPos >= _rcLimit) throw new InvalidDataException("Truncated LZMA range stream");
                    _rcRange <<= 8;
                    _rcCode = (_rcCode << 8) | _compBuf[_rcPos++];
                }
                return 1u;
            }
        }

        private uint DecodeSingleBit(ref ushort probRef)
        {
            uint prob = probRef;
            uint bound = (_rcRange >> 11) * prob;
            if (_rcCode < bound)
            {
                _rcRange = bound;
                probRef = (ushort)(prob + ((uint)(BitModelTotal - prob) >> NumMoveBits));
                if (_rcRange < TopValue)
                {
                    if (_rcPos >= _rcLimit) throw new InvalidDataException("Truncated LZMA range stream");
                    _rcRange <<= 8;
                    _rcCode = (_rcCode << 8) | _compBuf[_rcPos++];
                }
                return 0u;
            }
            else
            {
                _rcRange -= bound;
                _rcCode -= bound;
                probRef = (ushort)(prob - (prob >> NumMoveBits));
                if (_rcRange < TopValue)
                {
                    if (_rcPos >= _rcLimit) throw new InvalidDataException("Truncated LZMA range stream");
                    _rcRange <<= 8;
                    _rcCode = (_rcCode << 8) | _compBuf[_rcPos++];
                }
                return 1u;
            }
        }

        private uint DecodeDirectBits(int numBits)
        {
            uint res = 0u;
            for (int i = numBits; i > 0; i--)
            {
                _rcRange >>= 1;
                uint t = (_rcCode - _rcRange) >> 31;
                _rcCode -= _rcRange & (t - 1u);
                res = (res << 1) | (1u - t);
                if (_rcRange < TopValue)
                {
                    if (_rcPos >= _rcLimit) throw new InvalidDataException("Truncated LZMA range stream");
                    _rcRange <<= 8;
                    _rcCode = (_rcCode << 8) | _compBuf[_rcPos++];
                }
            }
            return res;
        }

        private int BitTreeDecode(ushort[] probs, int baseIdx, int numBits)
        {
            int m = 1;
            for (int i = 0; i < numBits; i++)
                m = (m << 1) | (int)DecodeBit(probs, baseIdx + m);
            return m - (1 << numBits);
        }

        private uint ReverseBitTreeDecode(ushort[] probs, int baseIdx, int numBits)
        {
            int m = 1;
            uint symbol = 0u;
            for (int i = 0; i < numBits; i++)
            {
                uint bit = DecodeBit(probs, baseIdx + m);
                m = (m << 1) | (int)bit;
                symbol |= bit << i;
            }
            return symbol;
        }

        private int DecodeLen(ref ushort choice, ref ushort choice2, ushort[] low, ushort[] mid, ushort[] high, int posState)
        {
            if (DecodeSingleBit(ref choice) == 0u)
                return BitTreeDecode(low, posState << 3, 3);
            if (DecodeSingleBit(ref choice2) == 0u)
                return 8 + BitTreeDecode(mid, posState << 3, 3);
            return 16 + BitTreeDecode(high, 0, 8);
        }

        private void EnsureOutChunkCapacity(int needed)
        {
            if (_outChunkBuf.Length < needed)
                _outChunkBuf = new byte[needed];
        }

        private void DecodeNextChunk()
        {
            _outChunkPos = 0;
            _outChunkLen = 0;
            if (_eof) return;

            int control = _inner.ReadByte();
            if (control < 0) throw new EndOfStreamException("Unexpected EOF reading LZMA2 control byte");
            if (control == 0x00)
            {
                _eof = true;
                return;
            }

            if (control == 0x01 || control == 0x02)
            {
                if (control == 0x01)
                {
                    _windowPos = 0;
                    _windowFull = false;
                    _totalPos = 0;
                    _dicResetNeeded = false;
                    _stateResetNeeded = true;
                }
                else if (_dicResetNeeded)
                {
                    throw new InvalidDataException("LZMA2 uncompressed chunk before dictionary reset");
                }
                byte[] szBuf = new byte[2];
                ReadExact(szBuf, 0, 2);
                int rawLen = ((szBuf[0] << 8) | szBuf[1]) + 1;
                EnsureOutChunkCapacity(rawLen);
                ReadExact(_outChunkBuf, 0, rawLen);
                int first = Math.Min(rawLen, _windowSize - _windowPos);
                Buffer.BlockCopy(_outChunkBuf, 0, _window, _windowPos, first);
                _windowPos += first;
                if (_windowPos == _windowSize)
                {
                    _windowPos = 0;
                    _windowFull = true;
                }
                int remRaw = rawLen - first;
                int srcOff = first;
                while (remRaw > 0)
                {
                    int take = remRaw < _windowSize ? remRaw : _windowSize;
                    Buffer.BlockCopy(_outChunkBuf, srcOff, _window, 0, take);
                    srcOff += take;
                    remRaw -= take;
                    if (take == _windowSize)
                    {
                        _windowPos = 0;
                        _windowFull = true;
                    }
                    else
                    {
                        _windowPos = take;
                    }
                }
                _totalPos += (ulong)rawLen;
                _outChunkLen = rawLen;
                return;
            }

            if (control < 0x80)
                throw new InvalidDataException("Invalid LZMA2 control byte: 0x" + control.ToString("X2"));

            int resetMode = (control >> 5) & 3;
            byte[] hdr = new byte[4];
            ReadExact(hdr, 0, 4);
            int uncompSize = (((control & 0x1F) << 16) | (hdr[0] << 8) | hdr[1]) + 1;
            int compSize = ((hdr[2] << 8) | hdr[3]) + 1;

            if (resetMode == 3)
            {
                _windowPos = 0;
                _windowFull = false;
                _totalPos = 0;
                _dicResetNeeded = false;
            }
            else if (_dicResetNeeded)
            {
                throw new InvalidDataException("LZMA2 LZMA chunk before dictionary reset");
            }

            if (resetMode >= 2)
            {
                int prop = _inner.ReadByte();
                if (prop < 0 || prop >= 225)
                    throw new InvalidDataException("Invalid LZMA2 properties byte");
                int lc = prop % 9;
                int rem = prop / 9;
                int lp = rem % 5;
                int pb = rem / 5;
                if (lc + lp > 4)
                    throw new InvalidDataException("Invalid LZMA2 lc+lp properties");
                _lc = lc;
                _lp = lp;
                _pb = pb;
                _lpMask = (1UL << lp) - 1UL;
                _pbMask = (1UL << pb) - 1UL;
                int litSize = 0x300 << (lc + lp);
                if (_litProbs.Length != litSize)
                    _litProbs = new ushort[litSize];
                _propsSet = true;
            }
            else if (!_propsSet)
            {
                throw new InvalidDataException("LZMA2 properties not initialized");
            }

            if (resetMode >= 1)
                ResetState();
            else if (_stateResetNeeded)
                throw new InvalidDataException("LZMA2 state not initialized");

            if (compSize < 5)
                throw new InvalidDataException("LZMA2 compressed chunk too short");
            ReadExact(_compBuf, 0, compSize);
            if (_compBuf[0] != 0)
                throw new InvalidDataException("Invalid LZMA range coder leading byte");

            _rcRange = 0xFFFFFFFFu;
            _rcCode = ((uint)_compBuf[1] << 24) | ((uint)_compBuf[2] << 16) | ((uint)_compBuf[3] << 8) | _compBuf[4];
            _rcPos = 5;
            _rcLimit = compSize;

            EnsureOutChunkCapacity(uncompSize);
            int outIdx = 0;

            while (outIdx < uncompSize)
            {
                int posState = (int)(_totalPos & _pbMask);
                if (DecodeBit(_isMatch, (_state << 4) + posState) == 0u)
                {
                    byte prevByte = (_windowPos == 0 && !_windowFull) ? (byte)0 : GetWindowByte(0u);
                    int litSubIdx = ((int)(_totalPos & _lpMask) << _lc) + (prevByte >> (8 - _lc));
                    int litBase = litSubIdx * 0x300;
                    uint symbol = 1u;
                    if (_state >= 7)
                    {
                        if (_rep0 >= (uint)_windowSize || (!_windowFull && _rep0 >= (uint)_windowPos))
                            throw new InvalidDataException("Invalid LZMA literal match distance");
                        byte matchByte = GetWindowByte(_rep0);
                        do
                        {
                            uint matchBit = (uint)((matchByte >> 7) & 1);
                            matchByte <<= 1;
                            uint bit = DecodeBit(_litProbs, litBase + (int)(((1u + matchBit) << 8) + symbol));
                            symbol = (symbol << 1) | bit;
                            if (matchBit != bit)
                            {
                                while (symbol < 0x100u)
                                    symbol = (symbol << 1) | DecodeBit(_litProbs, litBase + (int)symbol);
                                break;
                            }
                        } while (symbol < 0x100u);
                    }
                    else
                    {
                        while (symbol < 0x100u)
                            symbol = (symbol << 1) | DecodeBit(_litProbs, litBase + (int)symbol);
                    }
                    byte lit = (byte)symbol;
                    _window[_windowPos] = lit;
                    _windowPos++;
                    if (_windowPos == _windowSize)
                    {
                        _windowPos = 0;
                        _windowFull = true;
                    }
                    _outChunkBuf[outIdx++] = lit;
                    _totalPos++;
                    if (_state < 4) _state = 0;
                    else if (_state < 10) _state -= 3;
                    else _state -= 6;
                }
                else
                {
                    int matchLen;
                    if (DecodeBit(_isRep, _state) != 0u)
                    {
                        if (DecodeBit(_isRepG0, _state) == 0u)
                        {
                            if (DecodeBit(_isRep0Long, (_state << 4) + posState) == 0u)
                            {
                                _state = _state < 7 ? 9 : 11;
                                if (_rep0 >= (uint)_windowSize || (!_windowFull && _rep0 >= (uint)_windowPos))
                                    throw new InvalidDataException("Invalid LZMA short-rep distance");
                                byte b = GetWindowByte(_rep0);
                                _window[_windowPos] = b;
                                _windowPos++;
                                if (_windowPos == _windowSize)
                                {
                                    _windowPos = 0;
                                    _windowFull = true;
                                }
                                _outChunkBuf[outIdx++] = b;
                                _totalPos++;
                                continue;
                            }
                        }
                        else
                        {
                            uint dist;
                            if (DecodeBit(_isRepG1, _state) == 0u)
                            {
                                dist = _rep1;
                            }
                            else
                            {
                                if (DecodeBit(_isRepG2, _state) == 0u)
                                {
                                    dist = _rep2;
                                }
                                else
                                {
                                    dist = _rep3;
                                    _rep3 = _rep2;
                                }
                                _rep2 = _rep1;
                            }
                            _rep1 = _rep0;
                            _rep0 = dist;
                        }
                        matchLen = DecodeLen(ref _repLenChoice, ref _repLenChoice2, _repLenLow, _repLenMid, _repLenHigh, posState) + 2;
                        _state = _state < 7 ? 8 : 11;
                    }
                    else
                    {
                        _rep3 = _rep2;
                        _rep2 = _rep1;
                        _rep1 = _rep0;
                        int len = DecodeLen(ref _lenChoice, ref _lenChoice2, _lenLow, _lenMid, _lenHigh, posState);
                        matchLen = len + 2;
                        _state = _state < 7 ? 7 : 10;
                        int lenToPosState = len < 4 ? len : 3;
                        uint posSlot = (uint)BitTreeDecode(_posSlotProbs, lenToPosState << 6, 6);
                        if (posSlot < 4u)
                        {
                            _rep0 = posSlot;
                        }
                        else
                        {
                            int numDirectBits = (int)(posSlot >> 1) - 1;
                            uint dist = (2u | (posSlot & 1u)) << numDirectBits;
                            if (posSlot < 14u)
                            {
                                dist += ReverseBitTreeDecode(_posDecoders, (int)(dist - posSlot) - 1, numDirectBits);
                            }
                            else
                            {
                                dist += DecodeDirectBits(numDirectBits - 4) << 4;
                                dist += ReverseBitTreeDecode(_posAlignProbs, 0, 4);
                            }
                            _rep0 = dist;
                        }
                    }

                    if (_rep0 >= (uint)_windowSize || (!_windowFull && _rep0 >= (uint)_windowPos))
                        throw new InvalidDataException("Invalid LZMA match distance");
                    if (outIdx + matchLen > uncompSize)
                        throw new InvalidDataException("LZMA match exceeds chunk boundary");

                    int src = _windowPos - (int)_rep0 - 1;
                    if (src < 0) src += _windowSize;
                    bool disjoint = src < _windowPos ? (src + matchLen <= _windowPos) : (_windowPos + matchLen <= src);
                    if (disjoint && src + matchLen <= _windowSize && _windowPos + matchLen <= _windowSize)
                    {
                        Buffer.BlockCopy(_window, src, _window, _windowPos, matchLen);
                        Buffer.BlockCopy(_window, _windowPos, _outChunkBuf, outIdx, matchLen);
                        _windowPos += matchLen;
                        if (_windowPos == _windowSize)
                        {
                            _windowPos = 0;
                            _windowFull = true;
                        }
                        outIdx += matchLen;
                    }
                    else
                    {
                        for (int k = 0; k < matchLen; k++)
                        {
                            byte b = _window[src];
                            src++;
                            if (src == _windowSize) src = 0;
                            _window[_windowPos] = b;
                            _windowPos++;
                            if (_windowPos == _windowSize)
                            {
                                _windowPos = 0;
                                _windowFull = true;
                            }
                            _outChunkBuf[outIdx++] = b;
                        }
                    }
                    _totalPos += (ulong)matchLen;
                }
            }

            if (_rcCode != 0u || _rcPos != _rcLimit)
                throw new InvalidDataException("LZMA2 chunk range decoder did not terminate cleanly");

            _outChunkLen = uncompSize;
        }

        public override int Read(byte[] buffer, int offset, int count)
        {
            if (count <= 0) return 0;
            int totalRead = 0;
            while (totalRead < count)
            {
                if (_outChunkPos >= _outChunkLen)
                {
                    DecodeNextChunk();
                    if (_outChunkLen == 0) break;
                }
                int avail = _outChunkLen - _outChunkPos;
                int take = count - totalRead;
                if (take > avail) take = avail;
                Buffer.BlockCopy(_outChunkBuf, _outChunkPos, buffer, offset + totalRead, take);
                _outChunkPos += take;
                totalRead += take;
            }
            return totalRead;
        }
    }

    internal sealed class InstallOptions
    {
        public bool Silent;
        public bool UpdateMode;
        public bool AutoStart;
        public bool CreateDesktopShortcut = true;
        public bool RegisterPdfAssociation = true;
        public string InstallDir;
        public int PreviewState; // 0 = normal, 1..3 = UI preview
        public int PreviewCard = 1;
        public string PreviewCapturePath;
    }

    internal static class InstallEngine
    {
        public const string AppName = "Lucern";
        public const string ExeName = "Lucern.exe";
        public const string UninstallerName = "Uninstall Lucern.exe";
        public const string RegApp = @"Software\Lucern";
        public const string RegUninstall = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Lucern";
        public const string RegScheme = @"Software\Classes\lucern";
        public const string RegPdfProgId = @"Software\Classes\Lucern.PDF";
        public const string RegPdfExtOpenWith = @"Software\Classes\.pdf\OpenWithProgids";
        public const string RegAppCapabilities = @"Software\Lucern\Capabilities";
        public const string RegRegisteredApps = @"Software\RegisteredApplications";
        public const string RegApplicationsExe = @"Software\Classes\Applications\Lucern.exe";
        public const string MutexName = @"Local\Lucern-Install";
        public const string PayloadMagic = "LUCSFX01";
        public const string PayloadMagicLzma2 = "LUCSFX02";
        public const string SolidArchiveMagic = "LUCSAR01";
        public const string SolidArchiveTrailer = "LEND";

        public static string LongPath(string p)
        {
            if (string.IsNullOrEmpty(p)) return p;
            if (p.Length >= 240 && !p.StartsWith(@"\\?\"))
            {
                if (p.StartsWith(@"\\"))
                    return @"\\?\UNC\" + p.Substring(2);
                return @"\\?\" + p;
            }
            return p;
        }

        public static string GetLocalAppDataDir()
        {
            string envLocal = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            if (!string.IsNullOrWhiteSpace(envLocal)) return envLocal.Trim();
            return Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        }

        public static string GetDefaultInstallDir()
        {
            try
            {
                using (RegistryKey key = Registry.CurrentUser.OpenSubKey(RegApp))
                {
                    if (key != null)
                    {
                        string prev = key.GetValue("InstallDir") as string;
                        if (!string.IsNullOrEmpty(prev))
                            return prev.Trim();
                    }
                }
            }
            catch { }
            string local = GetLocalAppDataDir();
            return Path.Combine(local, "Programs", AppName);
        }

        public static string GetDisplayVersion()
        {
            try
            {
                object[] attrs = Assembly.GetExecutingAssembly().GetCustomAttributes(typeof(AssemblyInformationalVersionAttribute), false);
                if (attrs.Length > 0)
                {
                    string v = ((AssemblyInformationalVersionAttribute)attrs[0]).InformationalVersion;
                    if (!string.IsNullOrEmpty(v)) return v.Trim();
                }
            }
            catch { }
            return "1.4.5";
        }

        // Compute the 8-byte-aligned end of the PE section table.
        // Authenticode signing appends PKCS#7 certificates AFTER the overlay, never altering section raw offsets.
        public static long ComputePePayloadOffset(Stream fs)
        {
            BinaryReader br = new BinaryReader(fs, Encoding.ASCII, true);
            fs.Seek(0, SeekOrigin.Begin);
            if (br.ReadUInt16() != 0x5A4D) // "MZ"
                throw new InvalidDataException("Invalid PE DOS header");
            fs.Seek(0x3C, SeekOrigin.Begin);
            int peOffset = br.ReadInt32();
            fs.Seek(peOffset, SeekOrigin.Begin);
            if (br.ReadUInt32() != 0x00004550) // "PE\0\0"
                throw new InvalidDataException("Invalid PE signature");
            // COFF header: Machine(2), NumberOfSections(2), TimeDateStamp(4), PtrSym(4), NumSym(4), SizeOfOptionalHeader(2), Characteristics(2)
            br.ReadUInt16();
            ushort numSections = br.ReadUInt16();
            fs.Seek(12, SeekOrigin.Current);
            ushort optHeaderSize = br.ReadUInt16();
            br.ReadUInt16(); // Characteristics
            fs.Seek(optHeaderSize, SeekOrigin.Current);

            long maxEnd = 0;
            for (int i = 0; i < numSections; i++)
            {
                fs.Seek(16, SeekOrigin.Current); // Name(8) + VirtualSize(4) + VirtualAddress(4)
                uint rawSize = br.ReadUInt32();
                uint rawPtr = br.ReadUInt32();
                fs.Seek(16, SeekOrigin.Current); // Relocs/Lines/Characteristics
                long end = (long)rawPtr + (long)rawSize;
                if (end > maxEnd) maxEnd = end;
            }
            return (maxEnd + 7L) & ~7L;
        }

        private static bool BytesEqual(byte[] a, byte[] b)
        {
            if (a == null || b == null || a.Length != b.Length) return false;
            int diff = 0;
            for (int i = 0; i < a.Length; i++) diff |= (a[i] ^ b[i]);
            return diff == 0;
        }

        public static bool IsProtectedWorkspacePath(string candidatePath)
        {
            string localAppData = GetLocalAppDataDir();
            string p1 = Path.GetFullPath(Path.Combine(localAppData, "Lucern", "workspace")).TrimEnd('\\');
            string p2 = Path.GetFullPath(Path.Combine(localAppData, "Open DeepTutor", "workspace")).TrimEnd('\\');
            string cur = Path.GetFullPath(candidatePath).TrimEnd('\\');
            while (!string.IsNullOrEmpty(cur))
            {
                if (string.Equals(cur, p1, StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(cur, p2, StringComparison.OrdinalIgnoreCase))
                    return true;
                string parent = Path.GetDirectoryName(cur);
                if (string.IsNullOrEmpty(parent) || string.Equals(parent, cur, StringComparison.OrdinalIgnoreCase))
                    break;
                cur = parent.TrimEnd('\\');
            }
            return false;
        }

        private static bool SupportsQuitFlag()
        {
            string localAppData = GetLocalAppDataDir();
            List<string> roots = new List<string>();
            string testHome = Environment.GetEnvironmentVariable("OPEN_DEEPTUTOR_TEST_HOME");
            if (!string.IsNullOrWhiteSpace(testHome)) roots.Add(testHome.Trim());
            roots.Add(Path.Combine(localAppData, "Lucern"));
            roots.Add(Path.Combine(localAppData, "Open DeepTutor"));
            Regex rx = new Regex("\"supports_quit_flag\"\\s*:\\s*true\\b", RegexOptions.IgnoreCase);
            foreach (string root in roots)
            {
                try
                {
                    string p = Path.Combine(root, "workspace", "data", "user", ".runtime", "desktop-runtime.json");
                    if (File.Exists(p))
                    {
                        string content = File.ReadAllText(p, Encoding.UTF8);
                        if (rx.IsMatch(content))
                            return true;
                    }
                }
                catch { }
            }
            return false;
        }

        // ADR-A2: Gracefully stop any running/tray-minimized Lucern via --quit-if-running.
        // Never forcefully terminates processes.
        private static bool GracefulStopLucern(string installDir)
        {
            string exePath = Path.Combine(installDir, ExeName);
            if (!File.Exists(exePath))
                return true;

            int maxPolls = SupportsQuitFlag() ? 96 : 10;
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = exePath;
                psi.Arguments = "--quit-if-running";
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                using (Process p = Process.Start(psi))
                {
                    if (p != null) p.WaitForExit(5000);
                }
            }
            catch { }

            for (int i = 0; i < maxPolls; i++)
            {
                IntPtr h = NativeMethods.CreateFileW(
                    LongPath(exePath),
                    NativeMethods.GENERIC_WRITE,
                    0,
                    IntPtr.Zero,
                    NativeMethods.OPEN_EXISTING,
                    0,
                    IntPtr.Zero);
                if (h != NativeMethods.INVALID_HANDLE_VALUE)
                {
                    NativeMethods.CloseHandle(h);
                    return true;
                }
                if (!File.Exists(exePath))
                    return true;
                Thread.Sleep(500);
            }
            return false;
        }

        private static bool CheckPayloadRoot(string rootDir)
        {
            string exe = Path.Combine(rootDir, ExeName);
            string res = Path.Combine(rootDir, "resources");
            string seed = Path.Combine(res, "seed", "runtime.json");
            string runtime = Path.Combine(res, "runtime");
            if (!File.Exists(LongPath(exe))) return false;
            if (!Directory.Exists(LongPath(res))) return false;
            if (!File.Exists(LongPath(seed))) return false;
            if (!Directory.Exists(LongPath(runtime))) return false;
            try
            {
                return Directory.GetFileSystemEntries(LongPath(runtime)).Length > 0;
            }
            catch { return false; }
        }

        private static void MovePath(string src, string dst)
        {
            string lSrc = LongPath(src);
            string lDst = LongPath(dst);
            if (Directory.Exists(lSrc))
                Directory.Move(lSrc, lDst);
            else if (File.Exists(lSrc))
                File.Move(lSrc, lDst);
            else
                throw new FileNotFoundException("Missing entry during transaction move", src);
        }

        private static void SafeDeleteTree(string path)
        {
            try
            {
                string lp = LongPath(path);
                if (File.Exists(lp))
                {
                    File.SetAttributes(lp, FileAttributes.Normal);
                    File.Delete(lp);
                    return;
                }
                if (!Directory.Exists(lp)) return;
                foreach (string f in Directory.GetFiles(lp))
                {
                    try
                    {
                        string lf = LongPath(f);
                        File.SetAttributes(lf, FileAttributes.Normal);
                        File.Delete(lf);
                    }
                    catch { }
                }
                foreach (string d in Directory.GetDirectories(lp))
                {
                    SafeDeleteTree(d);
                }
                Directory.Delete(lp, false);
            }
            catch { }
        }

        private static void CreateShortcut(string lnkPath, string targetExe, string workDir, string description)
        {
            string dir = Path.GetDirectoryName(lnkPath);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);

            IShellLinkW link = (IShellLinkW)new ShellLinkCoClass();
            try
            {
                link.SetPath(targetExe);
                link.SetWorkingDirectory(workDir);
                link.SetIconLocation(targetExe, 0);
                link.SetDescription(description);
                System.Runtime.InteropServices.ComTypes.IPersistFile pf = (System.Runtime.InteropServices.ComTypes.IPersistFile)link;
                pf.Save(lnkPath, false);
            }
            finally
            {
                Marshal.FinalReleaseComObject(link);
            }
        }

        private static void WriteFailLog(string failStep, string installDir, string detail)
        {
            try
            {
                string p = Path.Combine(Path.GetTempPath(), "lucern-install-error.txt");
                string line = failStep + "|" + (installDir ?? "");
                if (!string.IsNullOrEmpty(detail)) line += "|" + detail.Replace("\r", " ").Replace("\n", " ");
                File.WriteAllText(p, line, new UTF8Encoding(false));
            }
            catch { }
        }

        private static void WriteFailLog(string failStep, string installDir)
        {
            WriteFailLog(failStep, installDir, null);
        }

        private static void WritePdfAssociationEntries(string exePath)
        {
            using (RegistryKey prog = Registry.CurrentUser.CreateSubKey(RegPdfProgId))
            {
                prog.SetValue("", "Lucern PDF Document", RegistryValueKind.String);
                prog.SetValue("FriendlyTypeName", "Lucern PDF Document", RegistryValueKind.String);
            }
            using (RegistryKey ico = Registry.CurrentUser.CreateSubKey(RegPdfProgId + @"\DefaultIcon"))
            {
                ico.SetValue("", exePath + ",0", RegistryValueKind.String);
            }
            using (RegistryKey openKey = Registry.CurrentUser.CreateSubKey(RegPdfProgId + @"\shell\open"))
            {
                openKey.SetValue("", "使用 Lucern 打开", RegistryValueKind.String);
                openKey.SetValue("Icon", exePath + ",0", RegistryValueKind.String);
            }
            using (RegistryKey cmd = Registry.CurrentUser.CreateSubKey(RegPdfProgId + @"\shell\open\command"))
            {
                cmd.SetValue("", "\"" + exePath + "\" \"%1\"", RegistryValueKind.String);
            }
            // Register strictly in OpenWithProgids + Capabilities so the user's existing default PDF reader is never hijacked.
            using (RegistryKey openWith = Registry.CurrentUser.CreateSubKey(RegPdfExtOpenWith))
            {
                openWith.SetValue("Lucern.PDF", "", RegistryValueKind.String);
            }
            using (RegistryKey cap = Registry.CurrentUser.CreateSubKey(RegAppCapabilities))
            {
                cap.SetValue("ApplicationName", "Lucern", RegistryValueKind.String);
                cap.SetValue("ApplicationDescription", "Lucern · 澄灯 — 本地 AI 学习书桌与 PDF 伴读工作台", RegistryValueKind.String);
            }
            using (RegistryKey assoc = Registry.CurrentUser.CreateSubKey(RegAppCapabilities + @"\FileAssociations"))
            {
                assoc.SetValue(".pdf", "Lucern.PDF", RegistryValueKind.String);
            }
            using (RegistryKey regApps = Registry.CurrentUser.CreateSubKey(RegRegisteredApps))
            {
                regApps.SetValue("Lucern", RegAppCapabilities, RegistryValueKind.String);
            }
            using (RegistryKey appExe = Registry.CurrentUser.CreateSubKey(RegApplicationsExe))
            {
                appExe.SetValue("FriendlyAppName", "Lucern", RegistryValueKind.String);
            }
            using (RegistryKey appSup = Registry.CurrentUser.CreateSubKey(RegApplicationsExe + @"\SupportedTypes"))
            {
                appSup.SetValue(".pdf", "", RegistryValueKind.String);
            }
            using (RegistryKey appCmd = Registry.CurrentUser.CreateSubKey(RegApplicationsExe + @"\shell\open\command"))
            {
                appCmd.SetValue("", "\"" + exePath + "\" \"%1\"", RegistryValueKind.String);
            }
        }

        private static void ClearPdfAssociationEntries()
        {
            try { Registry.CurrentUser.DeleteSubKeyTree(RegPdfProgId, false); } catch { }
            try { Registry.CurrentUser.DeleteSubKeyTree(RegAppCapabilities, false); } catch { }
            try { Registry.CurrentUser.DeleteSubKeyTree(RegApplicationsExe, false); } catch { }
            try
            {
                using (RegistryKey openWith = Registry.CurrentUser.OpenSubKey(RegPdfExtOpenWith, true))
                {
                    if (openWith != null) openWith.DeleteValue("Lucern.PDF", false);
                }
            }
            catch { }
            try
            {
                using (RegistryKey regApps = Registry.CurrentUser.OpenSubKey(RegRegisteredApps, true))
                {
                    if (regApps != null) regApps.DeleteValue("Lucern", false);
                }
            }
            catch { }
        }

        private static void WriteRegistryEntries(string installDir, string version, bool registerPdfAssociation)
        {
            string exePath = Path.Combine(installDir, ExeName);
            string uninstPath = Path.Combine(installDir, UninstallerName);

            using (RegistryKey appKey = Registry.CurrentUser.CreateSubKey(RegApp))
            {
                appKey.SetValue("InstallDir", installDir, RegistryValueKind.String);
                appKey.SetValue("Version", version, RegistryValueKind.String);
            }

            using (RegistryKey unKey = Registry.CurrentUser.CreateSubKey(RegUninstall))
            {
                unKey.SetValue("DisplayName", "Lucern for Windows", RegistryValueKind.String);
                unKey.SetValue("DisplayVersion", version, RegistryValueKind.String);
                unKey.SetValue("Publisher", "Lucern Project", RegistryValueKind.String);
                unKey.SetValue("DisplayIcon", exePath, RegistryValueKind.String);
                unKey.SetValue("InstallLocation", installDir, RegistryValueKind.String);
                unKey.SetValue("UninstallString", "\"" + uninstPath + "\"", RegistryValueKind.String);
                unKey.SetValue("NoModify", 1, RegistryValueKind.DWord);
                unKey.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                unKey.SetValue("EstimatedSize", 798720, RegistryValueKind.DWord);
            }

            using (RegistryKey sch = Registry.CurrentUser.CreateSubKey(RegScheme))
            {
                sch.SetValue("", "URL:Lucern Protocol", RegistryValueKind.String);
                sch.SetValue("URL Protocol", "", RegistryValueKind.String);
            }
            using (RegistryKey ico = Registry.CurrentUser.CreateSubKey(RegScheme + @"\DefaultIcon"))
            {
                ico.SetValue("", exePath + ",0", RegistryValueKind.String);
            }
            using (RegistryKey cmd = Registry.CurrentUser.CreateSubKey(RegScheme + @"\shell\open\command"))
            {
                cmd.SetValue("", "\"" + exePath + "\" \"%1\"", RegistryValueKind.String);
            }

            if (registerPdfAssociation)
                WritePdfAssociationEntries(exePath);
            else
                ClearPdfAssociationEntries();

            try { NativeMethods.SHChangeNotify(NativeMethods.SHCNE_ASSOCCHANGED, NativeMethods.SHCNF_IDLIST, IntPtr.Zero, IntPtr.Zero); }
            catch { }
        }

        private static List<string> ParseTopLevelEntries(string stageDir)
        {
            List<string> result = new List<string>();
            string manifestPath = Path.Combine(stageDir, ".lucern-payload-manifest.json");
            if (File.Exists(LongPath(manifestPath)))
            {
                string raw = File.ReadAllText(LongPath(manifestPath), Encoding.UTF8);
                MatchCollection matches = Regex.Matches(raw, "\"([^\"]+)\"");
                HashSet<string> seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (Match m in matches)
                {
                    string v = m.Groups[1].Value.Trim();
                    if (v.Length == 0 || v == "entries" || v == "version") continue;
                    if (v.IndexOf('\\') >= 0 || v.IndexOf('/') >= 0 || v == "." || v == "..") continue;
                    string candidate = Path.Combine(stageDir, v);
                    if ((File.Exists(LongPath(candidate)) || Directory.Exists(LongPath(candidate))) && seen.Add(v))
                        result.Add(v);
                }
                if (seen.Add(".lucern-payload-manifest.json"))
                    result.Add(".lucern-payload-manifest.json");
            }
            if (result.Count == 0)
            {
                foreach (string entry in Directory.GetFileSystemEntries(LongPath(stageDir)))
                {
                    string name = Path.GetFileName(entry);
                    if (!string.IsNullOrEmpty(name)) result.Add(name);
                }
            }
            return result;
        }

        // Keep the user-supplied absolute path verbatim (like NSIS /D=): GetFullPath would expand 8.3 short
        // names (e.g. RUNNER~1 -> runneradmin), so registry/shortcut paths would no longer match what was requested.
        public static string NormalizeInstallDir(string requested)
        {
            string raw = (requested ?? "").Trim().Trim('"').Replace('/', '\\');
            string trimmed = raw.TrimEnd('\\');
            bool cleanAbsolute = trimmed.Length >= 3 && Path.IsPathRooted(trimmed) &&
                (trimmed[1] == ':' || trimmed.StartsWith(@"\\")) &&
                trimmed.IndexOf(@"\.\", StringComparison.Ordinal) < 0 &&
                trimmed.IndexOf(@"\..", StringComparison.Ordinal) < 0 &&
                !trimmed.EndsWith(@"\.", StringComparison.Ordinal) &&
                trimmed.IndexOf("\\\\", 2, StringComparison.Ordinal) < 0;
            if (cleanAbsolute) return trimmed;
            return Path.GetFullPath(raw.Length == 0 ? "." : raw).TrimEnd('\\');
        }

        private static void ReadStreamExact(Stream s, byte[] buf, int offset, int count)
        {
            int done = 0;
            while (done < count)
            {
                int n = s.Read(buf, offset + done, count - done);
                if (n <= 0) throw new EndOfStreamException("Truncated solid installer payload");
                done += n;
            }
        }

        private static void ExtractSolidArchive(
            Stream archiveStream,
            string stageDir,
            string stageRootFull,
            long expectedUncompressedBytes,
            Action<int, string> report)
        {
            byte[] magicBuf = new byte[12];
            ReadStreamExact(archiveStream, magicBuf, 0, 12);
            if (Encoding.ASCII.GetString(magicBuf, 0, 8) != SolidArchiveMagic)
                throw new InvalidDataException("Invalid LUCSAR01 solid archive header");
            uint entryCount = BitConverter.ToUInt32(magicBuf, 8);
            if (entryCount == 0 || entryCount > 500000u)
                throw new InvalidDataException("Invalid solid archive entry count: " + entryCount);

            byte[] entryHdr = new byte[3];
            byte[] sizeBuf = new byte[8];
            byte[] copyBuf = new byte[65536];
            long bytesDone = 12;
            int lastPct = 10;

            for (uint i = 0; i < entryCount; i++)
            {
                ReadStreamExact(archiveStream, entryHdr, 0, 3);
                byte flags = entryHdr[0];
                if (flags != 0 && flags != 1)
                    throw new InvalidDataException("Invalid solid archive entry flag: " + flags);
                int pathLen = BitConverter.ToUInt16(entryHdr, 1);
                if (pathLen <= 0 || pathLen > 4096)
                    throw new InvalidDataException("Invalid solid archive entry path length");

                byte[] pathBytes = new byte[pathLen];
                ReadStreamExact(archiveStream, pathBytes, 0, pathLen);
                ReadStreamExact(archiveStream, sizeBuf, 0, 8);
                long fileSize = BitConverter.ToInt64(sizeBuf, 0);
                if (fileSize < 0 || (flags == 1 && fileSize != 0))
                    throw new InvalidDataException("Invalid solid archive entry size");

                string rawName = Encoding.UTF8.GetString(pathBytes);
                if (rawName.StartsWith("/") || rawName.StartsWith("\\") || rawName.IndexOf(':') >= 0)
                    throw new InvalidDataException("Solid archive path rejected: " + rawName);
                string rel = rawName.Replace('/', '\\').TrimStart('\\');
                if (string.IsNullOrEmpty(rel))
                    throw new InvalidDataException("Empty solid archive entry path");
                string destPath = Path.GetFullPath(Path.Combine(stageDir, rel));
                if (!destPath.StartsWith(stageRootFull, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("Zip-slip entry rejected: " + rawName);

                if (flags == 1)
                {
                    Directory.CreateDirectory(LongPath(destPath));
                }
                else
                {
                    string parent = Path.GetDirectoryName(destPath);
                    if (!string.IsNullOrEmpty(parent))
                        Directory.CreateDirectory(LongPath(parent));
                    using (FileStream os = new FileStream(LongPath(destPath), FileMode.Create, FileAccess.Write, FileShare.None))
                    {
                        long rem = fileSize;
                        while (rem > 0)
                        {
                            int want = rem > copyBuf.Length ? copyBuf.Length : (int)rem;
                            int n = archiveStream.Read(copyBuf, 0, want);
                            if (n <= 0) throw new EndOfStreamException("Truncated file entry: " + rawName);
                            os.Write(copyBuf, 0, n);
                            rem -= n;
                            bytesDone += n;
                            if (report != null && expectedUncompressedBytes > 0)
                            {
                                int pct = 10 + (int)((Math.Min(bytesDone, expectedUncompressedBytes) * 68L) / expectedUncompressedBytes);
                                if (pct > lastPct)
                                {
                                    lastPct = pct;
                                    string stageMsg = pct < 48
                                        ? "正在部署本地隔离 Python 3.12 与 SymPy 验算引擎..."
                                        : "正在部署原版开源教材与 79 套离线实验台...";
                                    report(pct, stageMsg);
                                }
                            }
                        }
                    }
                }
                bytesDone += 3 + pathLen + 8;

                if (report != null)
                {
                    int pct;
                    if (expectedUncompressedBytes > 0)
                        pct = 10 + (int)((Math.Min(bytesDone, expectedUncompressedBytes) * 68L) / expectedUncompressedBytes);
                    else
                        pct = 10 + (int)(((long)(i + 1) * 68L) / entryCount);
                    if (pct > lastPct || i + 1 == entryCount)
                    {
                        lastPct = pct;
                        string stageMsg = pct < 48
                            ? "正在部署本地隔离 Python 3.12 与 SymPy 验算引擎..."
                            : "正在部署原版开源教材与 79 套离线实验台...";
                        report(pct, stageMsg);
                    }
                }
            }

            byte[] trailer = new byte[4];
            ReadStreamExact(archiveStream, trailer, 0, 4);
            if (Encoding.ASCII.GetString(trailer, 0, 4) != SolidArchiveTrailer)
                throw new InvalidDataException("Missing LUCSAR01 end trailer");
        }

        public static bool RunInstall(InstallOptions opts, Action<int, string> report, out string userError)
        {
            userError = null;
            string installDir = NormalizeInstallDir(opts.InstallDir);
            string version = GetDisplayVersion();
            string failStep = "mutex";
            string txDir = null;
            string stageDir = null;
            string backupDir = null;
            bool restoreFailed = false;
            bool autostartLaunched = false;

            bool createdNew = false;
            Mutex mutex = null;
            try
            {
                mutex = new Mutex(false, MutexName, out createdNew);
                if (!createdNew)
                {
                    WriteFailLog(failStep, installDir);
                    userError = "另一个 Lucern 安装进程正在运行，请稍候重试。";
                    return false;
                }

                if (report != null) report(3, "正在校验安装目录与权限...");
                failStep = "protect_workspace";
                if (IsProtectedWorkspacePath(installDir))
                {
                    WriteFailLog(failStep, installDir);
                    userError = "不能将程序安装在学习数据目录（workspace）内部，请选择其他目录。";
                    return false;
                }

                failStep = "stage_dir";
                Directory.CreateDirectory(LongPath(installDir));
                txDir = Path.Combine(installDir, ".lucern-tx-" + Guid.NewGuid().ToString("N").Substring(0, 8));
                stageDir = Path.Combine(txDir, "s");
                backupDir = Path.Combine(txDir, "b");
                Directory.CreateDirectory(LongPath(stageDir));
                Directory.CreateDirectory(LongPath(backupDir));

                // Verify and extract embedded PE-aligned payload (LUCSFX02 solid LZMA2 or LUCSFX01 ZIP)
                failStep = "verify_payload";
                if (report != null) report(6, "正在校验安装包数字摘要与完整性...");
                string selfPath = Assembly.GetExecutingAssembly().Location;
                using (FileStream fs = new FileStream(selfPath, FileMode.Open, FileAccess.Read, FileShare.Read))
                {
                    long payloadOffset = ComputePePayloadOffset(fs);
                    if (payloadOffset + 64 > fs.Length)
                        throw new InvalidDataException("Missing embedded SFX payload header");
                    fs.Seek(payloadOffset, SeekOrigin.Begin);
                    byte[] header = new byte[64];
                    int hr = fs.Read(header, 0, 64);
                    string magic = hr == 64 ? Encoding.ASCII.GetString(header, 0, 8) : "";
                    bool isLzma2 = magic == PayloadMagicLzma2;
                    bool isZip = magic == PayloadMagic;
                    if (!isLzma2 && !isZip)
                        throw new InvalidDataException("Invalid LUCSFX01/LUCSFX02 header magic");

                    long payloadLength = BitConverter.ToInt64(header, 8);
                    if (payloadLength <= 0 || payloadOffset + 64 + payloadLength > fs.Length)
                        throw new InvalidDataException("Truncated SFX payload");

                    byte[] expectedSha = new byte[32];
                    Buffer.BlockCopy(header, 16, expectedSha, 0, 32);

                    // Stream SHA-256 verification before any decompression or disk writes
                    using (SHA256 sha = SHA256.Create())
                    {
                        byte[] buf = new byte[1024 * 128];
                        long rem = payloadLength;
                        fs.Seek(payloadOffset + 64, SeekOrigin.Begin);
                        while (rem > 0)
                        {
                            int toRead = rem > buf.Length ? buf.Length : (int)rem;
                            int got = fs.Read(buf, 0, toRead);
                            if (got <= 0) throw new EndOfStreamException();
                            sha.TransformBlock(buf, 0, got, null, 0);
                            rem -= got;
                        }
                        sha.TransformFinalBlock(new byte[0], 0, 0);
                        if (!BytesEqual(sha.Hash, expectedSha))
                            throw new InvalidDataException("Embedded payload SHA-256 mismatch");
                    }

                    failStep = "extract_files";
                    string stageRootFull = Path.GetFullPath(stageDir);
                    if (!stageRootFull.EndsWith("\\")) stageRootFull += "\\";

                    if (isLzma2)
                    {
                        uint dictSize = BitConverter.ToUInt32(header, 48);
                        long uncompressedSize = BitConverter.ToInt64(header, 52);
                        using (SubStream sub = new SubStream(fs, payloadOffset + 64, payloadLength))
                        using (Lzma2DecoderStream lzma = new Lzma2DecoderStream(sub, (int)dictSize))
                        {
                            ExtractSolidArchive(lzma, stageDir, stageRootFull, uncompressedSize, report);
                        }
                    }
                    else
                    {
                        using (SubStream sub = new SubStream(fs, payloadOffset + 64, payloadLength))
                        using (ZipArchive zip = new ZipArchive(sub, ZipArchiveMode.Read, true))
                        {
                            int total = zip.Entries.Count;
                            if (total <= 0) throw new InvalidDataException("Empty payload archive");
                            int done = 0;
                            byte[] copyBuf = new byte[65536];

                            foreach (ZipArchiveEntry entry in zip.Entries)
                            {
                                string rel = entry.FullName.Replace('/', '\\').TrimStart('\\');
                                if (string.IsNullOrEmpty(rel)) { done++; continue; }
                                string destPath = Path.GetFullPath(Path.Combine(stageDir, rel));
                                if (!destPath.StartsWith(stageRootFull, StringComparison.OrdinalIgnoreCase))
                                    throw new InvalidDataException("Zip-slip entry rejected: " + entry.FullName);

                                if (entry.FullName.EndsWith("/") || entry.FullName.EndsWith("\\"))
                                {
                                    Directory.CreateDirectory(LongPath(destPath));
                                }
                                else
                                {
                                    string parent = Path.GetDirectoryName(destPath);
                                    if (!string.IsNullOrEmpty(parent))
                                        Directory.CreateDirectory(LongPath(parent));
                                    using (Stream es = entry.Open())
                                    using (FileStream os = new FileStream(LongPath(destPath), FileMode.Create, FileAccess.Write, FileShare.None))
                                    {
                                        int n;
                                        while ((n = es.Read(copyBuf, 0, copyBuf.Length)) > 0)
                                            os.Write(copyBuf, 0, n);
                                    }
                                }

                                done++;
                                if (report != null && (done == total || (done % 45) == 0))
                                {
                                    int pct = 10 + (int)((done * 68L) / total);
                                    string stageMsg = pct < 48
                                        ? "正在部署本地隔离 Python 3.12 与 SymPy 验算引擎..."
                                        : "正在部署原版开源教材与 79 套离线实验台...";
                                    report(pct, stageMsg);
                                }
                            }
                        }
                    }
                }

                failStep = "check_payload_stage";
                if (!CheckPayloadRoot(stageDir))
                {
                    WriteFailLog(failStep, installDir);
                    userError = "安装包内容不完整，请重新下载安装包后再试。";
                    return false;
                }

                // Detect existing Lucern installation vs fresh directory collision
                failStep = "check_existing";
                bool existingApp = false;
                try
                {
                    using (RegistryKey key = Registry.CurrentUser.OpenSubKey(RegApp))
                    {
                        string regDir = key != null ? (key.GetValue("InstallDir") as string) : null;
                        if (!string.IsNullOrEmpty(regDir) &&
                            string.Equals(Path.GetFullPath(regDir).TrimEnd('\\'), Path.GetFullPath(installDir).TrimEnd('\\'), StringComparison.OrdinalIgnoreCase) &&
                            File.Exists(LongPath(Path.Combine(installDir, ExeName))) &&
                            File.Exists(LongPath(Path.Combine(installDir, "resources", "seed", "runtime.json"))))
                        {
                            existingApp = true;
                        }
                    }
                }
                catch { }

                List<string> packagedEntries = ParseTopLevelEntries(stageDir);
                failStep = "check_entry";
                if (!existingApp)
                {
                    if (File.Exists(LongPath(Path.Combine(installDir, UninstallerName))))
                    {
                        WriteFailLog(failStep, installDir);
                        userError = "目标目录已有同名安装文件，请选择专用空白目录安装。";
                        return false;
                    }
                    foreach (string entry in packagedEntries)
                    {
                        string dst = Path.Combine(installDir, entry);
                        if (File.Exists(LongPath(dst)) || Directory.Exists(LongPath(dst)))
                        {
                            WriteFailLog(failStep, installDir);
                            userError = "目标目录存在同名冲突文件（" + entry + "），请选择专用目录重试。";
                            return false;
                        }
                    }
                }

                failStep = "graceful_stop";
                if (report != null) report(82, "正在检查并平滑关闭运行中的 Lucern...");
                if (!GracefulStopLucern(installDir))
                {
                    WriteFailLog(failStep, installDir);
                    userError = "Lucern 仍被占用。请从系统托盘退出 Lucern 后重试。原安装文件已保留。";
                    return false;
                }

                // Atomic LIFO Backup -> Publish -> Post-Check -> Shortcuts & Registry
                Stack<string> backedUp = new Stack<string>();
                Stack<string> published = new Stack<string>();
                try
                {
                    failStep = "backup_entry";
                    if (report != null) report(86, "正在执行原子发布与注册系统入口...");
                    foreach (string entry in packagedEntries)
                    {
                        string dst = Path.Combine(installDir, entry);
                        if (File.Exists(LongPath(dst)) || Directory.Exists(LongPath(dst)))
                        {
                            MovePath(dst, Path.Combine(backupDir, entry));
                            backedUp.Push(entry);
                        }
                    }
                    // Also backup Uninstaller if not already in packagedEntries
                    if (!packagedEntries.Exists(delegate(string s) { return string.Equals(s, UninstallerName, StringComparison.OrdinalIgnoreCase); }))
                    {
                        string uDst = Path.Combine(installDir, UninstallerName);
                        if (File.Exists(LongPath(uDst)))
                        {
                            MovePath(uDst, Path.Combine(backupDir, UninstallerName));
                            backedUp.Push(UninstallerName);
                        }
                    }

                    failStep = "publish_entry";
                    foreach (string entry in packagedEntries)
                    {
                        MovePath(Path.Combine(stageDir, entry), Path.Combine(installDir, entry));
                        published.Push(entry);
                    }

                    failStep = "check_payload_inst";
                    if (!CheckPayloadRoot(installDir))
                        throw new IOException("Post-publish payload verification failed");

                    failStep = "shortcuts_and_reg";
                    string exePath = Path.Combine(installDir, ExeName);
                    string smPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppName + ".lnk");
                    CreateShortcut(smPath, exePath, installDir, "Lucern · 澄灯");
                    if (opts.CreateDesktopShortcut || opts.Silent)
                    {
                        string dkPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppName + ".lnk");
                        CreateShortcut(dkPath, exePath, installDir, "Lucern · 澄灯");
                    }
                    WriteRegistryEntries(installDir, version, opts.RegisterPdfAssociation);
                }
                catch (Exception ex)
                {
                    if (!existingApp && string.Equals(failStep, "shortcuts_and_reg", StringComparison.Ordinal))
                    {
                        ClearPdfAssociationEntries();
                    }
                    // Reverse rollback published -> stageDir, then backupDir -> installDir
                    while (published.Count > 0)
                    {
                        string item = published.Pop();
                        try { MovePath(Path.Combine(installDir, item), Path.Combine(stageDir, item)); }
                        catch { restoreFailed = true; }
                    }
                    while (backedUp.Count > 0)
                    {
                        string item = backedUp.Pop();
                        try { MovePath(Path.Combine(backupDir, item), Path.Combine(installDir, item)); }
                        catch { restoreFailed = true; }
                    }
                    WriteFailLog(failStep, installDir, ex.GetType().Name + ": " + ex.Message);
                    userError = restoreFailed
                        ? "部分文件仍被占用，未能自动还原。请关闭其他程序。原文件备份位于 " + backupDir
                        : "安装未完成。请检查磁盘空间，退出 Lucern 后在专用目录重试。";
                    return false;
                }

                // Clear stale hot-switch staging pointer so newly installed version boots directly
                try
                {
                    string staleStaging = Path.Combine(GetLocalAppDataDir(), AppName, "staging-runtime.json");
                    if (File.Exists(staleStaging)) File.Delete(staleStaging);
                }
                catch { }

                // Launch app BEFORE deleting large backupDir when /AUTOSTART requested (zero 40s wait on updates!)
                if (opts.AutoStart && !autostartLaunched)
                {
                    autostartLaunched = true;
                    try
                    {
                        ProcessStartInfo psi = new ProcessStartInfo(Path.Combine(installDir, ExeName));
                        psi.WorkingDirectory = installDir;
                        psi.UseShellExecute = true;
                        Process.Start(psi);
                    }
                    catch { }
                }

                if (report != null) report(96, "正在清理临时事务目录...");
                SafeDeleteTree(stageDir);
                if (!restoreFailed)
                {
                    SafeDeleteTree(backupDir);
                    SafeDeleteTree(txDir);
                }

                if (report != null) report(100, "部署完成，书桌已就绪！");
                return true;
            }
            catch (Exception ex)
            {
                WriteFailLog(failStep, installDir, ex.GetType().Name + ": " + ex.Message);
                if (stageDir != null) SafeDeleteTree(stageDir);
                if (!restoreFailed && txDir != null) SafeDeleteTree(txDir);
                userError = "安装未完成。请检查磁盘空间，退出 Lucern 后在专用目录重试。";
                return false;
            }
            finally
            {
                if (mutex != null)
                {
                    if (createdNew)
                    {
                        try { mutex.ReleaseMutex(); } catch { }
                    }
                    mutex.Dispose();
                }
            }
        }
    }

    internal sealed class CarouselSlide
    {
        public string ResourceName;
        public string Kicker;
        public string Headline;
        public string Description;
        public string PillTitle;
        public string PillSub;
    }

    internal sealed class SetupWindow : Window
    {
        private readonly InstallOptions _opts;
        private readonly string _version;
        private string _installDir;

        private TextBlock _titleLabel;
        private TextBlock _verPillText;
        private Button _closeBtn;
        private Grid _state1View;
        private Grid _state2View;
        private Grid _state3View;

        private TextBox _pathBox;
        private CheckBox _desktopCb;
        private CheckBox _pdfAssocCb;

        private Image _carouselImg;
        private TextBlock _slideKicker;
        private TextBlock _slideHeadline;
        private TextBlock _slideDesc;
        private readonly List<Border> _pillBorders = new List<Border>();
        private readonly List<TextBlock> _pillTitles = new List<TextBlock>();
        private readonly List<TextBlock> _pillSubs = new List<TextBlock>();
        private readonly List<BitmapImage> _slideBitmaps = new List<BitmapImage>();
        private DispatcherTimer _carouselTimer;
        private int _currentSlide;

        private TextBlock _progressStatus;
        private TextBlock _progressPct;
        private Border _progressFill;

        public int ExitCode { get; private set; }

        private static readonly CarouselSlide[] Slides = new CarouselSlide[]
        {
            new CarouselSlide
            {
                ResourceName = "carousel_01.jpg",
                Kicker = "• 特色 1 / 3 · 原版 PDF 伴读与追问树",
                Headline = "划选任意公式或段落，\n秒出解剖卡与追问树",
                Description = "保留原版教材一字不差的高清排版，点击公式符号原式高亮联动，支持原地多层钻取追问与跨页溯源跳回。",
                PillTitle = "01 伴读追问",
                PillSub = "高亮 · 追问"
            },
            new CarouselSlide
            {
                ResourceName = "carousel_02.jpg",
                Kicker = "• 特色 2 / 3 · SymPy 一题一图 3D 引擎",
                Headline = "后台先算准 SymPy，\n当场编译 3D 交互图",
                Description = "拒绝 AI 瞎画草图：本地 SymPy 算准斜高与二面角，再经确定性几何主板生成可调参、多视角切换的交互图解。",
                PillTitle = "02 一题一图",
                PillSub = "SymPy 验算"
            },
            new CarouselSlide
            {
                ResourceName = "carousel_03.jpg",
                Kicker = "• 特色 3 / 3 · 考纲破题手册",
                Headline = "吃透整套期末真题，\n看到 X 立刻做 Y",
                Description = "自动拆解真题分值权重、自然语言微调冲刺天数，联动原卷题干高亮、防坑红线与 3 秒认题型盲测。",
                PillTitle = "03 破题手册",
                PillSub = "分值 · 破题"
            }
        };

        public SetupWindow(InstallOptions opts)
        {
            _opts = opts;
            _version = InstallEngine.GetDisplayVersion();
            _installDir = opts.InstallDir;
            ExitCode = 0;

            Title = "Lucern · 澄灯 安装程序";
            Width = 752;
            Height = 472;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            ResizeMode = ResizeMode.NoResize;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            FontFamily = new FontFamily("Microsoft YaHei UI, Segoe UI, sans-serif");
            TextOptions.SetTextFormattingMode(this, TextFormattingMode.Ideal);
            RenderOptions.SetBitmapScalingMode(this, BitmapScalingMode.HighQuality);

            LoadSlideBitmaps();
            BuildUi();

            Loaded += OnLoaded;
        }

        private static SolidColorBrush BrushOf(string hex)
        {
            SolidColorBrush b = (SolidColorBrush)new BrushConverter().ConvertFromString(hex);
            b.Freeze();
            return b;
        }

        private static BitmapImage LoadResourceBitmap(string resName)
        {
            try
            {
                using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(resName))
                {
                    if (s == null) return null;
                    BitmapImage img = new BitmapImage();
                    img.BeginInit();
                    img.CacheOption = BitmapCacheOption.OnLoad;
                    img.StreamSource = s;
                    img.EndInit();
                    img.Freeze();
                    return img;
                }
            }
            catch { return null; }
        }

        private void LoadSlideBitmaps()
        {
            foreach (CarouselSlide sl in Slides)
            {
                _slideBitmaps.Add(LoadResourceBitmap(sl.ResourceName));
            }
        }

        private void OnLoaded(object sender, RoutedEventArgs e)
        {
            if (_opts.PreviewState == 1)
            {
                ShowState(1);
            }
            else if (_opts.PreviewState == 2)
            {
                ShowState(2);
                int idx = Math.Max(0, Math.Min(Slides.Length - 1, _opts.PreviewCard - 1));
                SelectSlide(idx, false);
                SetProgress(68, "正在部署本地隔离 Python 3.12 与 SymPy 验算引擎...");
            }
            else if (_opts.PreviewState == 3)
            {
                ShowState(3);
            }
            else if (_opts.UpdateMode)
            {
                BeginInstall();
            }
            else
            {
                ShowState(1);
            }

            if (!string.IsNullOrEmpty(_opts.PreviewCapturePath))
            {
                DispatcherTimer capTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
                capTimer.Tick += delegate
                {
                    capTimer.Stop();
                    CaptureWindowToPng(_opts.PreviewCapturePath);
                    Close();
                };
                capTimer.Start();
            }
        }

        private void CaptureWindowToPng(string outPath)
        {
            try
            {
                UpdateLayout();
                double dpiScale = 2.0;
                int pw = (int)Math.Round(ActualWidth * dpiScale);
                int ph = (int)Math.Round(ActualHeight * dpiScale);
                RenderTargetBitmap rtb = new RenderTargetBitmap(pw, ph, 96.0 * dpiScale, 96.0 * dpiScale, PixelFormats.Pbgra32);
                rtb.Render(this);
                PngBitmapEncoder enc = new PngBitmapEncoder();
                enc.Frames.Add(BitmapFrame.Create(rtb));
                string dir = Path.GetDirectoryName(outPath);
                if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                using (FileStream fs = File.Create(outPath))
                {
                    enc.Save(fs);
                }
            }
            catch { }
        }

        private void BuildUi()
        {
            Border shadowHost = new Border();
            shadowHost.Margin = new Thickness(16);
            shadowHost.Width = 720;
            shadowHost.Height = 440;
            shadowHost.CornerRadius = new CornerRadius(14);
            shadowHost.Background = BrushOf("#FAF6F0");
            shadowHost.Effect = new DropShadowEffect
            {
                BlurRadius = 22,
                ShadowDepth = 6,
                Opacity = 0.22,
                Color = (Color)ColorConverter.ConvertFromString("#1A140F")
            };

            // Inner clipped container ensures dark panels clip cleanly to exact 14px rounded corners
            Grid clipped = new Grid();
            clipped.Width = 720;
            clipped.Height = 440;
            clipped.Clip = new RectangleGeometry(new Rect(0, 0, 720, 440), 14, 14);
            clipped.RowDefinitions.Add(new RowDefinition { Height = new GridLength(42) });
            clipped.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });

            // Top Titlebar
            Border titleBar = BuildTitleBar();
            Grid.SetRow(titleBar, 0);
            clipped.Children.Add(titleBar);

            // Stage host
            Grid stageHost = new Grid();
            Grid.SetRow(stageHost, 1);

            _state1View = BuildState1Welcome();
            _state2View = BuildState2Installing();
            _state3View = BuildState3Done();

            stageHost.Children.Add(_state1View);
            stageHost.Children.Add(_state2View);
            stageHost.Children.Add(_state3View);
            clipped.Children.Add(stageHost);

            // Crisp 1px warm outer stroke overlaid on top
            Border frameStroke = new Border();
            frameStroke.CornerRadius = new CornerRadius(14);
            frameStroke.BorderBrush = BrushOf("#DDD3C5");
            frameStroke.BorderThickness = new Thickness(1);
            frameStroke.IsHitTestVisible = false;

            Grid wrapper = new Grid();
            wrapper.Children.Add(clipped);
            wrapper.Children.Add(frameStroke);
            shadowHost.Child = wrapper;
            Content = shadowHost;
        }

        private Border BuildTitleBar()
        {
            Border bar = new Border
            {
                Background = BrushOf("#FAF6F0"),
                BorderBrush = BrushOf("#EAE1D4"),
                BorderThickness = new Thickness(0, 0, 0, 1)
            };
            bar.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e)
            {
                if (e.ButtonState == MouseButtonState.Pressed) DragMove();
            };

            DockPanel dock = new DockPanel { Margin = new Thickness(16, 0, 10, 0), VerticalAlignment = VerticalAlignment.Center };

            StackPanel left = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            BitmapImage mark = LoadResourceBitmap("mark.png");
            if (mark != null)
            {
                left.Children.Add(new Image { Source = mark, Width = 18, Height = 18, Margin = new Thickness(0, 0, 8, 0) });
            }
            _titleLabel = new TextBlock
            {
                Text = "Lucern · 澄灯",
                FontSize = 13,
                FontWeight = FontWeights.SemiBold,
                Foreground = BrushOf("#1C1814"),
                VerticalAlignment = VerticalAlignment.Center
            };
            left.Children.Add(_titleLabel);

            _verPillText = new TextBlock
            {
                Text = "v" + _version,
                FontSize = 10.5,
                Foreground = BrushOf("#6E6256")
            };
            Border verPill = new Border
            {
                Background = BrushOf("#EFE7DB"),
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(8, 2, 8, 2),
                Margin = new Thickness(8, 0, 0, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = _verPillText
            };
            left.Children.Add(verPill);
            DockPanel.SetDock(left, Dock.Left);
            dock.Children.Add(left);

            StackPanel winBtns = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
            Button minBtn = MakeChromeButton("—");
            minBtn.Click += delegate { WindowState = WindowState.Minimized; };
            _closeBtn = MakeChromeButton("×");
            _closeBtn.FontSize = 15;
            _closeBtn.Click += delegate { Close(); };
            winBtns.Children.Add(minBtn);
            winBtns.Children.Add(_closeBtn);
            DockPanel.SetDock(winBtns, Dock.Right);
            dock.Children.Add(winBtns);

            bar.Child = dock;
            return bar;
        }

        private static Button MakeChromeButton(string label)
        {
            Button b = new Button
            {
                Content = label,
                Width = 30,
                Height = 28,
                FontSize = 12,
                Background = Brushes.Transparent,
                BorderThickness = new Thickness(0),
                Foreground = BrushOf("#74685C"),
                Cursor = Cursors.Hand
            };
            ControlTemplate tpl = new ControlTemplate(typeof(Button));
            FrameworkElementFactory bd = new FrameworkElementFactory(typeof(Border));
            bd.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(6));
            FrameworkElementFactory cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Center);
            cp.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Center);
            bd.AppendChild(cp);
            tpl.VisualTree = bd;
            b.Template = tpl;
            b.MouseEnter += delegate { b.Background = BrushOf("#EFE7DB"); };
            b.MouseLeave += delegate { b.Background = Brushes.Transparent; };
            return b;
        }

        private static Button MakePrimaryButton(string text, double width, double height)
        {
            Button btn = new Button
            {
                Content = text,
                Height = height,
                FontSize = 14,
                FontWeight = FontWeights.SemiBold,
                Foreground = Brushes.White,
                Background = BrushOf("#C04A26"),
                BorderThickness = new Thickness(0),
                Cursor = Cursors.Hand,
                HorizontalAlignment = double.IsNaN(width) ? HorizontalAlignment.Left : HorizontalAlignment.Center
            };
            if (!double.IsNaN(width)) btn.Width = width;
            else btn.Padding = new Thickness(24, 0, 24, 0);

            ControlTemplate tpl = new ControlTemplate(typeof(Button));
            FrameworkElementFactory bd = new FrameworkElementFactory(typeof(Border));
            bd.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(10));
            bd.SetValue(Border.PaddingProperty, new TemplateBindingExtension(Button.PaddingProperty));
            FrameworkElementFactory cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Center);
            cp.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Center);
            bd.AppendChild(cp);
            tpl.VisualTree = bd;
            btn.Template = tpl;
            btn.MouseEnter += delegate { btn.Background = BrushOf("#A83E1E"); };
            btn.MouseLeave += delegate { btn.Background = BrushOf("#C04A26"); };
            return btn;
        }

        // STATE 1: Warm-paper left stage + Obsidian 3-promise panel right
        private Grid BuildState1Welcome()
        {
            Grid g = new Grid { Visibility = Visibility.Visible };
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(416) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(304) });

            // Left warm paper stage
            Border leftStage = new Border
            {
                Background = BrushOf("#FAF6F0"),
                Padding = new Thickness(28, 22, 26, 20)
            };
            Grid leftGrid = new Grid();
            leftGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            leftGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            StackPanel hero = new StackPanel();
            Border iconBadge = new Border
            {
                Width = 48,
                Height = 48,
                CornerRadius = new CornerRadius(12),
                Background = BrushOf("#FFFDF9"),
                BorderBrush = BrushOf("#E6DDD0"),
                BorderThickness = new Thickness(1),
                HorizontalAlignment = HorizontalAlignment.Left,
                Margin = new Thickness(0, 0, 0, 18),
                Effect = new DropShadowEffect { BlurRadius = 10, ShadowDepth = 2, Opacity = 0.08, Color = Colors.Black }
            };
            BitmapImage mark = LoadResourceBitmap("mark.png");
            if (mark != null)
            {
                iconBadge.Child = new Image { Source = mark, Width = 30, Height = 30, VerticalAlignment = VerticalAlignment.Center, HorizontalAlignment = HorizontalAlignment.Center };
            }
            hero.Children.Add(iconBadge);

            hero.Children.Add(new TextBlock
            {
                Text = "先真算，再讲透。\n安装 Lucern 书桌",
                FontSize = 24,
                FontWeight = FontWeights.Bold,
                Foreground = BrushOf("#181411"),
                LineHeight = 32,
                Margin = new Thickness(0, 0, 0, 10)
            });

            hero.Children.Add(new TextBlock
            {
                Text = "单用户免管理员安装，内置隔离 Python 与 SymPy 验算引擎，装完即读开源教材、零配置开用。",
                FontSize = 12.2,
                Foreground = BrushOf("#61574C"),
                TextWrapping = TextWrapping.Wrap,
                LineHeight = 19,
                Margin = new Thickness(0, 0, 0, 16)
            });

            Button installBtn = MakePrimaryButton("一键安装 Lucern · 约 15 秒", double.NaN, 44);
            installBtn.Click += delegate { BeginInstall(); };
            hero.Children.Add(installBtn);

            Grid.SetRow(hero, 0);
            leftGrid.Children.Add(hero);

            // Bottom path + checkbox controls
            StackPanel bottomBox = new StackPanel();
            Border pathRow = new Border
            {
                Background = BrushOf("#FFFDF9"),
                BorderBrush = BrushOf("#E3DACD"),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(9),
                Padding = new Thickness(10, 6, 8, 6),
                Margin = new Thickness(0, 0, 0, 8)
            };
            DockPanel pathDock = new DockPanel();
            Button browseBtn = new Button
            {
                Content = "更改位置",
                FontSize = 11.5,
                FontWeight = FontWeights.SemiBold,
                Foreground = BrushOf("#C04A26"),
                Background = Brushes.Transparent,
                BorderThickness = new Thickness(0),
                Cursor = Cursors.Hand,
                Padding = new Thickness(6, 2, 4, 2),
                VerticalAlignment = VerticalAlignment.Center
            };
            browseBtn.Click += OnBrowseFolder;
            DockPanel.SetDock(browseBtn, Dock.Right);
            pathDock.Children.Add(browseBtn);

            _pathBox = new TextBox
            {
                Text = FormatDisplayPath(_installDir),
                ToolTip = _installDir,
                IsReadOnly = true,
                BorderThickness = new Thickness(0),
                Background = Brushes.Transparent,
                FontFamily = new FontFamily("Consolas, Microsoft YaHei UI"),
                FontSize = 11.2,
                Foreground = BrushOf("#4B4239"),
                VerticalAlignment = VerticalAlignment.Center
            };
            pathDock.Children.Add(_pathBox);
            pathRow.Child = pathDock;
            bottomBox.Children.Add(pathRow);

            StackPanel metaRow = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _desktopCb = new CheckBox
            {
                Content = "创建桌面快捷方式",
                IsChecked = true,
                FontSize = 11.2,
                Foreground = BrushOf("#5F554A"),
                VerticalAlignment = VerticalAlignment.Center
            };
            metaRow.Children.Add(_desktopCb);
            metaRow.Children.Add(new TextBlock
            {
                Text = " · 约 780 MB · 升级保留全部笔记",
                FontSize = 11.2,
                Foreground = BrushOf("#85796B"),
                VerticalAlignment = VerticalAlignment.Center
            });
            bottomBox.Children.Add(metaRow);

            _pdfAssocCb = new CheckBox
            {
                Content = "注册 .pdf「打开方式 → Lucern」（保留原有默认阅读器）",
                IsChecked = _opts.RegisterPdfAssociation,
                FontSize = 11.2,
                Foreground = BrushOf("#5F554A"),
                Margin = new Thickness(0, 5, 0, 0),
                VerticalAlignment = VerticalAlignment.Center
            };
            bottomBox.Children.Add(_pdfAssocCb);

            Grid.SetRow(bottomBox, 1);
            leftGrid.Children.Add(bottomBox);
            leftStage.Child = leftGrid;
            Grid.SetColumn(leftStage, 0);
            g.Children.Add(leftStage);

            // Right obsidian promise panel
            Border rightPanel = new Border
            {
                Background = BrushOf("#161311"),
                Padding = new Thickness(20, 20, 20, 18)
            };
            Grid rightGrid = new Grid();
            rightGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            rightGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            rightGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            TextBlock kicker = new TextBlock
            {
                Text = "开箱即享 3 项本地承诺",
                FontSize = 12,
                FontWeight = FontWeights.SemiBold,
                Foreground = BrushOf("#E58D4F"),
                Margin = new Thickness(0, 0, 0, 14)
            };
            Grid.SetRow(kicker, 0);
            rightGrid.Children.Add(kicker);

            StackPanel cards = new StackPanel();
            cards.Children.Add(MakePromiseCard("内置 SymPy 隔离沙箱", "不污染本机 Python/Conda，数理题后台先算准再落笔。"));
            cards.Children.Add(MakePromiseCard("3 份原版开源教材预装", "无需先配 API Key，打开即体验双语伴读与 79 套实验台。"));
            cards.Children.Add(MakePromiseCard("100% 本地隐私 · Apache-2.0", "笔记、错题与知识库全留本机硬盘，自带 API 原价直连。"));
            Grid.SetRow(cards, 1);
            rightGrid.Children.Add(cards);

            TextBlock footNote = new TextBlock
            {
                Text = "Windows 10/11 64 位 · 支持应用内无感热更新",
                FontSize = 10.8,
                Foreground = BrushOf("#887D71"),
                Margin = new Thickness(0, 6, 0, 0)
            };
            Grid.SetRow(footNote, 2);
            rightGrid.Children.Add(footNote);

            rightPanel.Child = rightGrid;
            Grid.SetColumn(rightPanel, 1);
            g.Children.Add(rightPanel);
            return g;
        }

        private static Border MakePromiseCard(string title, string desc)
        {
            Border b = new Border
            {
                Background = BrushOf("#1F1B18"),
                BorderBrush = BrushOf("#312B25"),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(13, 10, 13, 11),
                Margin = new Thickness(0, 0, 0, 10)
            };
            StackPanel sp = new StackPanel();
            sp.Children.Add(new TextBlock
            {
                Text = title,
                FontSize = 12.5,
                FontWeight = FontWeights.SemiBold,
                Foreground = BrushOf("#F7F2EA"),
                Margin = new Thickness(0, 0, 0, 4)
            });
            sp.Children.Add(new TextBlock
            {
                Text = desc,
                FontSize = 11.2,
                Foreground = BrushOf("#ABA094"),
                TextWrapping = TextWrapping.Wrap,
                LineHeight = 16.5
            });
            b.Child = sp;
            return b;
        }

        // STATE 2: Obsidian real-run 3-card interactive carousel + warm-paper progress strip
        private Grid BuildState2Installing()
        {
            Grid g = new Grid { Visibility = Visibility.Collapsed };
            g.RowDefinitions.Add(new RowDefinition { Height = new GridLength(314) });
            g.RowDefinitions.Add(new RowDefinition { Height = new GridLength(84) });

            Border heroDark = new Border
            {
                Background = BrushOf("#161311"),
                Padding = new Thickness(20, 18, 20, 16)
            };
            Grid heroGrid = new Grid();
            heroGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(396) });
            heroGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(18) });
            heroGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(266) });

            // Left crisp real-run 16:10 screenshot frame (396 x 248)
            Border shotBorder = new Border
            {
                Width = 396,
                Height = 248,
                CornerRadius = new CornerRadius(10),
                Background = BrushOf("#FAF6F0"),
                BorderBrush = BrushOf("#3B342D"),
                BorderThickness = new Thickness(1),
                VerticalAlignment = VerticalAlignment.Center
            };
            Grid shotClip = new Grid
            {
                Width = 394,
                Height = 246,
                Clip = new RectangleGeometry(new Rect(0, 0, 394, 246), 9, 9)
            };
            _carouselImg = new Image
            {
                Stretch = Stretch.UniformToFill,
                Width = 394,
                Height = 246
            };
            RenderOptions.SetBitmapScalingMode(_carouselImg, BitmapScalingMode.HighQuality);
            shotClip.Children.Add(_carouselImg);
            shotBorder.Child = shotClip;
            Grid.SetColumn(shotBorder, 0);
            heroGrid.Children.Add(shotBorder);

            // Right feature copy + 3 interactive pills
            Grid copyGrid = new Grid { VerticalAlignment = VerticalAlignment.Stretch, Margin = new Thickness(0, 14, 0, 14) };
            copyGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            copyGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            StackPanel copyStack = new StackPanel();
            _slideKicker = new TextBlock
            {
                FontSize = 11.2,
                FontWeight = FontWeights.SemiBold,
                Foreground = BrushOf("#E58D4F"),
                Margin = new Thickness(0, 0, 0, 8)
            };
            _slideHeadline = new TextBlock
            {
                FontSize = 17.5,
                FontWeight = FontWeights.Bold,
                Foreground = BrushOf("#FAF6F0"),
                LineHeight = 24,
                Margin = new Thickness(0, 0, 0, 10)
            };
            _slideDesc = new TextBlock
            {
                FontSize = 11.6,
                Foreground = BrushOf("#B8AEA2"),
                TextWrapping = TextWrapping.Wrap,
                LineHeight = 18
            };
            copyStack.Children.Add(_slideKicker);
            copyStack.Children.Add(_slideHeadline);
            copyStack.Children.Add(_slideDesc);
            Grid.SetRow(copyStack, 0);
            copyGrid.Children.Add(copyStack);

            // 3 clickable horizontal pills
            Grid pillsGrid = new Grid { Margin = new Thickness(0, 10, 0, 0) };
            for (int i = 0; i < Slides.Length; i++)
            {
                if (i > 0) pillsGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(6) });
                pillsGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

                int capturedIdx = i;
                TextBlock pt = new TextBlock { Text = Slides[i].PillTitle, FontSize = 10.6, FontWeight = FontWeights.SemiBold };
                TextBlock ps = new TextBlock { Text = Slides[i].PillSub, FontSize = 9.4, Margin = new Thickness(0, 2, 0, 0), TextTrimming = TextTrimming.CharacterEllipsis };
                StackPanel psp = new StackPanel();
                psp.Children.Add(pt);
                psp.Children.Add(ps);

                Border pb = new Border
                {
                    CornerRadius = new CornerRadius(8),
                    BorderThickness = new Thickness(1),
                    Padding = new Thickness(7, 6, 6, 6),
                    Cursor = Cursors.Hand,
                    Child = psp
                };
                pb.MouseLeftButtonUp += delegate
                {
                    SelectSlide(capturedIdx, true);
                    if (_carouselTimer != null)
                    {
                        _carouselTimer.Stop();
                        _carouselTimer.Start();
                    }
                };
                Grid.SetColumn(pb, i * 2);
                pillsGrid.Children.Add(pb);
                _pillBorders.Add(pb);
                _pillTitles.Add(pt);
                _pillSubs.Add(ps);
            }
            Grid.SetRow(pillsGrid, 1);
            copyGrid.Children.Add(pillsGrid);
            Grid.SetColumn(copyGrid, 2);
            heroGrid.Children.Add(copyGrid);

            heroDark.Child = heroGrid;
            Grid.SetRow(heroDark, 0);
            g.Children.Add(heroDark);

            // Bottom progress strip
            Border progStrip = new Border
            {
                Background = BrushOf("#FAF6F0"),
                Padding = new Thickness(24, 16, 24, 16)
            };
            StackPanel progStack = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            DockPanel labelRow = new DockPanel { Margin = new Thickness(0, 0, 0, 10) };
            _progressStatus = new TextBlock
            {
                Text = "正在准备安装 Lucern...",
                FontSize = 13,
                FontWeight = FontWeights.SemiBold,
                Foreground = BrushOf("#1E1A16")
            };
            _progressPct = new TextBlock
            {
                Text = "0%",
                FontSize = 13,
                FontWeight = FontWeights.Bold,
                Foreground = BrushOf("#C04A26"),
                HorizontalAlignment = HorizontalAlignment.Right
            };
            DockPanel.SetDock(_progressStatus, Dock.Left);
            DockPanel.SetDock(_progressPct, Dock.Right);
            labelRow.Children.Add(_progressStatus);
            labelRow.Children.Add(_progressPct);
            progStack.Children.Add(labelRow);

            Border track = new Border
            {
                Height = 8,
                CornerRadius = new CornerRadius(4),
                Background = BrushOf("#EADFD2"),
                HorizontalAlignment = HorizontalAlignment.Stretch
            };
            _progressFill = new Border
            {
                Height = 8,
                Width = 0,
                CornerRadius = new CornerRadius(4),
                Background = BrushOf("#C04A26"),
                HorizontalAlignment = HorizontalAlignment.Left
            };
            track.Child = _progressFill;
            progStack.Children.Add(track);
            progStrip.Child = progStack;

            Grid.SetRow(progStrip, 1);
            g.Children.Add(progStrip);

            SelectSlide(0, false);
            return g;
        }

        private void SelectSlide(int index, bool animate)
        {
            _currentSlide = index;
            CarouselSlide sl = Slides[index];
            _slideKicker.Text = sl.Kicker;
            _slideHeadline.Text = sl.Headline;
            _slideDesc.Text = sl.Description;
            if (index < _slideBitmaps.Count && _slideBitmaps[index] != null)
            {
                _carouselImg.Source = _slideBitmaps[index];
                if (animate)
                {
                    DoubleAnimation fade = new DoubleAnimation(0.55, 1.0, TimeSpan.FromMilliseconds(220));
                    _carouselImg.BeginAnimation(UIElement.OpacityProperty, fade);
                }
            }
            for (int i = 0; i < _pillBorders.Count; i++)
            {
                bool active = (i == index);
                _pillBorders[i].Background = BrushOf(active ? "#2E1A13" : "#1E1A17");
                _pillBorders[i].BorderBrush = BrushOf(active ? "#C04A26" : "#322B25");
                _pillTitles[i].Foreground = BrushOf(active ? "#FAF6F0" : "#9E9387");
                _pillSubs[i].Foreground = BrushOf(active ? "#E2956C" : "#70675D");
            }
        }

        // STATE 3: Warm glowing lamp finish screen
        private Grid BuildState3Done()
        {
            Grid g = new Grid
            {
                Visibility = Visibility.Collapsed,
                Background = BrushOf("#FAF6F0")
            };

            StackPanel center = new StackPanel
            {
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Center
            };

            // Lamp icon with subtle warm amber halo
            Grid iconHalo = new Grid { Width = 86, Height = 86, HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 0, 0, 14) };
            RadialGradientBrush halo = new RadialGradientBrush();
            halo.GradientStops.Add(new GradientStop((Color)ColorConverter.ConvertFromString("#38D97736"), 0.0));
            halo.GradientStops.Add(new GradientStop((Color)ColorConverter.ConvertFromString("#00D97736"), 1.0));
            iconHalo.Children.Add(new Border { Width = 86, Height = 86, CornerRadius = new CornerRadius(43), Background = halo });

            Border lampBox = new Border
            {
                Width = 60,
                Height = 60,
                CornerRadius = new CornerRadius(15),
                Background = BrushOf("#FFFDF9"),
                BorderBrush = BrushOf("#E6DDD0"),
                BorderThickness = new Thickness(1),
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center,
                Effect = new DropShadowEffect { BlurRadius = 14, ShadowDepth = 3, Opacity = 0.10, Color = Colors.Black }
            };
            BitmapImage mark = LoadResourceBitmap("mark.png");
            if (mark != null)
            {
                lampBox.Child = new Image { Source = mark, Width = 36, Height = 36, VerticalAlignment = VerticalAlignment.Center, HorizontalAlignment = HorizontalAlignment.Center };
            }
            iconHalo.Children.Add(lampBox);
            center.Children.Add(iconHalo);

            center.Children.Add(new TextBlock
            {
                Text = "书桌已备妥，随时开灯学习",
                FontSize = 23,
                FontWeight = FontWeights.Bold,
                Foreground = BrushOf("#181411"),
                HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 0, 0, 8)
            });

            center.Children.Add(new TextBlock
            {
                Text = "隔离 Python / SymPy 沙箱与原版开源体验章节均已部署完成。",
                FontSize = 12.8,
                Foreground = BrushOf("#6A6055"),
                HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 0, 0, 18)
            });

            StackPanel badgeRow = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 0, 0, 24)
            };
            badgeRow.Children.Add(MakeReadyPill("3 份开源原版教材"));
            badgeRow.Children.Add(MakeReadyPill("79 套离线实验台"));
            badgeRow.Children.Add(MakeReadyPill("SymPy 验算引擎"));
            center.Children.Add(badgeRow);

            Button launchBtn = MakePrimaryButton("立即点亮 Lucern · 澄灯 →", 244, 44);
            launchBtn.Click += delegate
            {
                if (_opts.PreviewState == 0)
                {
                    try
                    {
                        ProcessStartInfo psi = new ProcessStartInfo(Path.Combine(_installDir, InstallEngine.ExeName));
                        psi.WorkingDirectory = _installDir;
                        psi.UseShellExecute = true;
                        Process.Start(psi);
                    }
                    catch { }
                }
                Close();
            };
            center.Children.Add(launchBtn);

            TextBlock foot = new TextBlock
            {
                FontSize = 11.8,
                Foreground = BrushOf("#7E7367"),
                HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 16, 0, 0)
            };
            foot.Inlines.Add(new Run("也可随时从桌面图标或开始菜单启动 · "));
            Hyperlink link = new Hyperlink(new Run("查看中文更新日志"));
            link.Foreground = BrushOf("#B54725");
            link.TextDecorations = TextDecorations.Underline;
            link.Click += delegate
            {
                try { Process.Start(new ProcessStartInfo("https://github.com/ojos0885/Lucern/releases") { UseShellExecute = true }); } catch { }
            };
            foot.Inlines.Add(link);
            center.Children.Add(foot);

            g.Children.Add(center);
            return g;
        }

        private static Border MakeReadyPill(string text)
        {
            StackPanel sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            sp.Children.Add(new TextBlock
            {
                Text = "✓ ",
                FontSize = 11.8,
                FontWeight = FontWeights.Bold,
                Foreground = BrushOf("#1F7A4C")
            });
            sp.Children.Add(new TextBlock
            {
                Text = text,
                FontSize = 11.8,
                FontWeight = FontWeights.Medium,
                Foreground = BrushOf("#2D2721")
            });
            return new Border
            {
                Background = BrushOf("#FFFDF9"),
                BorderBrush = BrushOf("#E3DACE"),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(14),
                Padding = new Thickness(13, 6, 14, 6),
                Margin = new Thickness(5, 0, 5, 0),
                Child = sp
            };
        }

        private string FormatDisplayPath(string fullPath)
        {
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (!string.IsNullOrEmpty(local) && fullPath.StartsWith(local, StringComparison.OrdinalIgnoreCase))
            {
                return "%LOCALAPPDATA%" + fullPath.Substring(local.Length);
            }
            return fullPath;
        }

        private void OnBrowseFolder(object sender, RoutedEventArgs e)
        {
            using (System.Windows.Forms.FolderBrowserDialog dlg = new System.Windows.Forms.FolderBrowserDialog())
            {
                dlg.Description = "选择 Lucern · 澄灯 安装目录（建议专用目录）";
                dlg.SelectedPath = Directory.Exists(_installDir) ? _installDir : Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                if (dlg.ShowDialog() == System.Windows.Forms.DialogResult.OK && !string.IsNullOrEmpty(dlg.SelectedPath))
                {
                    string picked = dlg.SelectedPath.TrimEnd('\\');
                    if (!picked.EndsWith("\\" + InstallEngine.AppName, StringComparison.OrdinalIgnoreCase))
                        picked = Path.Combine(picked, InstallEngine.AppName);
                    _installDir = picked;
                    _pathBox.Text = FormatDisplayPath(_installDir);
                    _pathBox.ToolTip = _installDir;
                }
            }
        }

        private void ShowState(int state)
        {
            _state1View.Visibility = state == 1 ? Visibility.Visible : Visibility.Collapsed;
            _state2View.Visibility = state == 2 ? Visibility.Visible : Visibility.Collapsed;
            _state3View.Visibility = state == 3 ? Visibility.Visible : Visibility.Collapsed;

            if (state == 1)
            {
                _titleLabel.Text = "Lucern · 澄灯";
                _verPillText.Text = "v" + _version;
                _closeBtn.Visibility = Visibility.Visible;
            }
            else if (state == 2)
            {
                _titleLabel.Text = "正在安装 Lucern · 澄灯";
                _verPillText.Text = "v" + _version;
                _closeBtn.Visibility = Visibility.Collapsed;
            }
            else
            {
                _titleLabel.Text = "Lucern · 澄灯";
                _verPillText.Text = "已安装 v" + _version;
                _closeBtn.Visibility = Visibility.Visible;
            }
        }

        private void SetProgress(int pct, string msg)
        {
            if (pct < 0) pct = 0;
            if (pct > 100) pct = 100;
            _progressStatus.Text = msg;
            _progressPct.Text = pct + "%";
            _progressFill.Width = 672.0 * pct / 100.0;
        }

        private void BeginInstall()
        {
            _opts.InstallDir = _installDir;
            _opts.CreateDesktopShortcut = (_desktopCb.IsChecked == true);
            _opts.RegisterPdfAssociation = (_pdfAssocCb.IsChecked == true);
            ShowState(2);
            SetProgress(2, "正在校验安装环境与安装包完整性...");

            _carouselTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(4200) };
            _carouselTimer.Tick += delegate
            {
                SelectSlide((_currentSlide + 1) % Slides.Length, true);
            };
            _carouselTimer.Start();

            Thread worker = new Thread(delegate()
            {
                string err;
                bool ok = InstallEngine.RunInstall(
                    _opts,
                    delegate(int pct, string msg)
                    {
                        Dispatcher.BeginInvoke(new Action(delegate() { SetProgress(pct, msg); }));
                    },
                    out err);

                Dispatcher.BeginInvoke(new Action(delegate()
                {
                    if (_carouselTimer != null) _carouselTimer.Stop();
                    if (ok)
                    {
                        if (_opts.UpdateMode)
                        {
                            Close();
                        }
                        else
                        {
                            ShowState(3);
                        }
                    }
                    else
                    {
                        ExitCode = 2;
                        _closeBtn.Visibility = Visibility.Visible;
                        MessageBox.Show(this, err ?? "安装未完成。", "Lucern 安装程序", MessageBoxButton.OK, MessageBoxImage.Error);
                        ShowState(1);
                    }
                }));
            });
            worker.IsBackground = true;
            worker.SetApartmentState(ApartmentState.STA);
            worker.Start();
        }
    }

    public static class Program
    {
        // Parse NSIS-compatible flags including unquoted /D=<path with spaces and Chinese> at end of command line.
        private static InstallOptions ParseArgs(string[] args)
        {
            InstallOptions opts = new InstallOptions();
            opts.InstallDir = InstallEngine.GetDefaultInstallDir();

            string rawCmd = Environment.CommandLine ?? "";
            // Extract NSIS-style /D=... directly from raw command line to preserve spaces in unquoted paths
            Match dMatch = Regex.Match(rawCmd, @"(?:^|\s)/[Dd]=(?:""([^""]+)""|([^\r\n]+))$");
            if (dMatch.Success)
            {
                string dirVal = dMatch.Groups[1].Success ? dMatch.Groups[1].Value : dMatch.Groups[2].Value;
                if (!string.IsNullOrWhiteSpace(dirVal))
                    opts.InstallDir = dirVal.Trim().Trim('"');
            }

            foreach (string raw in args)
            {
                if (string.Equals(raw, "/S", StringComparison.OrdinalIgnoreCase))
                    opts.Silent = true;
                else if (string.Equals(raw, "/UPDATE", StringComparison.OrdinalIgnoreCase))
                    opts.UpdateMode = true;
                else if (string.Equals(raw, "/AUTOSTART", StringComparison.OrdinalIgnoreCase))
                    opts.AutoStart = true;
                else if (string.Equals(raw, "/NOPDF", StringComparison.OrdinalIgnoreCase))
                    opts.RegisterPdfAssociation = false;
                else if (raw.StartsWith("/D=", StringComparison.OrdinalIgnoreCase) && !dMatch.Success)
                {
                    string v = raw.Substring(3).Trim().Trim('"');
                    if (!string.IsNullOrEmpty(v)) opts.InstallDir = v;
                }
                else if (raw.StartsWith("--preview-state=", StringComparison.OrdinalIgnoreCase))
                {
                    int st;
                    if (int.TryParse(raw.Substring(16), out st)) opts.PreviewState = st;
                }
                else if (raw.StartsWith("--preview-card=", StringComparison.OrdinalIgnoreCase))
                {
                    int card;
                    if (int.TryParse(raw.Substring(15), out card)) opts.PreviewCard = card;
                }
                else if (raw.StartsWith("--preview-capture=", StringComparison.OrdinalIgnoreCase))
                {
                    opts.PreviewCapturePath = raw.Substring(18).Trim('"');
                }
            }
            return opts;
        }

        [STAThread]
        public static int Main(string[] args)
        {
            // Must run before any System.IO path API: enable \\?\ long paths for deep runtime trees.
            AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling", false);
            AppContext.SetSwitch("Switch.System.IO.BlockLongPaths", false);
            InstallOptions opts = ParseArgs(args);

            if (opts.Silent && opts.PreviewState == 0)
            {
                string err;
                bool ok = InstallEngine.RunInstall(opts, null, out err);
                return ok ? 0 : 2;
            }

            Application app = new Application();
            SetupWindow win = new SetupWindow(opts);
            app.Run(win);
            return win.ExitCode;
        }
    }
}
