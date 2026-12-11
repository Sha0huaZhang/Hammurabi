#!/usr/bin/env perl
# 生成 cli/python/hammc/testdata/cjk-ranges.txt —— `_is_cjk` 的唯一真理源。
#
# 为什么要用 Perl：`\p{Script=…}` / `\p{Block=…}` 是 Python 标准库没有的能力，
# 而这份表只有几十个区间，用 15 行 Perl 生成、入库、由两套实现读取，
# 比在两套实现里各手写一遍码位区间可靠得多。
#
# 用法：perl tools/oracle/cjk-ranges.pl > cli/python/hammc/testdata/cjk-ranges.txt
#
# 注意：必须写 `\p{Script=Han}` 而不是 `\p{Han}` —— 后者在本机 Perl 会错误地
# 匹配 U+00B7（MIDDLE DOT），静默给出假结果。
use strict; use warnings; use utf8; use feature 'unicode_strings';

my @scripts = qw(Han Hiragana Katakana Bopomofo);
my @blocks  = (
    'CJK_Symbols_And_Punctuation',
    'Halfwidth_And_Fullwidth_Forms',
    'CJK_Compatibility_Forms',
    'Small_Form_Variants',
    'Vertical_Forms',
);

# 刻意**不含 Hangul**：韩文用空格分词，把它算作"不需要补空格的 CJK"是错的。
#
# 额外补两个 Script=Common 的字符：日文里它们与假名连用，若算作非 CJK，
# 行尾遇到拉丁字母时会补出错误空格（`コー abc`）。
my %extra = map { $_ => 1 } (0x30FB, 0x30FC);    # 片假名中点、长音符
my $re = join '|', (map { "\\p{Script=$_}" } @scripts),
                   (map { "\\p{Block=$_}" } @blocks);
$re = qr/$re/;

my ($start, $prev);
sub flush {
    return unless defined $start;
    printf "%04X %04X\n", $start, $prev;
    undef $start;
}

for my $cp (0x0000 .. 0x10FFFF) {
    next if $cp >= 0xD800 && $cp <= 0xDFFF;      # 代理区
    if ($extra{$cp} || chr($cp) =~ $re) {
        if (defined $prev && $cp == $prev + 1) { $prev = $cp }
        else { flush(); $start = $prev = $cp }
    } else {
        flush(); undef $prev;
    }
}
flush();
