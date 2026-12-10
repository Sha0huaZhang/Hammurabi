#!/usr/bin/env perl
# cjk-ranges.pl 的测试。用核心模块 Test::More，不依赖 CPAN。
#
#   prove tools/oracle/t/          或   perl tools/oracle/t/cjk-ranges.t
#
# 这份测试存在的理由很具体：写这个生成器时，`\p{Han}` 曾静默匹配 U+00B7
# 并给出假结果，而生成器本身不报错。真理源出错是不可接受的，
# 所以它必须有测试。
use strict; use warnings; use utf8;
# 测试名里有中文：给输出句柄加编码层，否则 Test2 会警告 Wide character
BEGIN { binmode STDOUT, ':encoding(UTF-8)'; }
use Test::More;
use FindBin qw($Bin);
use File::Spec;
use File::Temp qw(tempdir);

my $root = File::Spec->rel2abs(File::Spec->catdir($Bin, '..', '..', '..'));
my $gen  = File::Spec->catfile($root, 'tools', 'oracle', 'cjk-ranges.pl');
my $data = File::Spec->catfile($root, 'docs', 'reference', 'testdata', 'cjk-ranges.txt');

ok(-f $gen,  '生成器存在');
ok(-f $data, '数据文件存在');

open my $fh, '-|', $^X, $gen or die "无法运行生成器: $!";   # $^X 是本 Perl 的路径
my @out = <$fh>;
close $fh;
chomp @out;

ok(@out > 20, "生成了足够多的区间（" . scalar(@out) . " 个）");

my @ranges;
for my $line (@out) {
    my ($lo, $hi) = $line =~ /^([0-9A-F]{4,6}) ([0-9A-F]{4,6})$/ or next;
    push @ranges, [ hex $lo, hex $hi ];
}
is(scalar @ranges, scalar @out, '每一行都是合法的「起 止」');

my $ordered = 1;
for my $i (1 .. $#ranges) {
    $ordered = 0 if $ranges[$i][0] <= $ranges[$i - 1][1];
}
ok($ordered, '区间升序且互不重叠');

my %in;
sub covered {
    my $cp = shift;
    my ($lo, $hi) = (0, $#ranges);
    while ($lo <= $hi) {
        my $mid = int(($lo + $hi) / 2);
        return 1 if $cp >= $ranges[$mid][0] && $cp <= $ranges[$mid][1];
        $cp < $ranges[$mid][0] ? ($hi = $mid - 1) : ($lo = $mid + 1);
    }
    return 0;
}

# 抽查：这些必须算 CJK
for my $case ([0x4E2D, '中'], [0x3042, 'あ'], [0x30A2, 'ア'],
              [0x30FC, 'ー'], [0x3005, '々'], [0x3001, '、'],
              [0x2E80, '部首'], [0x20000, '扩展B汉字 𠀀']) {
    ok(covered($case->[0]), sprintf('含 U+%04X（%s）', $case->[0], $case->[1]));
}

# 这些必须**不**算 CJK
for my $case ([0x0041, '拉丁 A'], [0xD55C, '韩文 한'], [0x0020, '空格']) {
    ok(!covered($case->[0]), sprintf('不含 U+%04X（%s）', $case->[0], $case->[1]));
}

# 入库的数据文件必须与重新生成的结果逐字节一致
my @committed = grep { !/^#/ && /\S/ } do {
    open my $d, '<:encoding(UTF-8)', $data or die $!;
    <$d>;
};
chomp @committed;
is_deeply(\@committed, \@out, '入库数据与生成器输出一致（未漂移）');

done_testing();
