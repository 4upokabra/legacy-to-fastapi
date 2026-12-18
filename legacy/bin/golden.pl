#!/usr/bin/env perl
# Golden master: runs the legacy Rating::calculate over every input case and
# prints the results. The output is committed as tests/golden/outputs.json;
# the new service must reproduce it exactly.
#
#   perl legacy/bin/golden.pl < tests/golden/inputs.json > tests/golden/outputs.json
use strict;
use warnings;
use FindBin;
use lib "$FindBin::Bin/../lib";
use JSON::PP;
use Rating qw(calculate);

binmode STDIN;
my $cases = decode_json(do { local $/; <STDIN> });

my @results;
for my $case (@$cases) {
    my $result = eval { calculate(%$case) };
    if ($result) {
        push @results, { case => $case->{case}, %$result };
    }
    else {
        (my $error = $@) =~ s/ at .+? line \d+.*//s;
        push @results, { case => $case->{case}, video_id => $case->{video_id}, error => $error };
    }
}

print JSON::PP->new->canonical->pretty->encode(\@results);
