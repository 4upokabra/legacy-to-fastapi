package Rating;

# Video rating, v2 (2014).
# Partners sort their feeds by this number. DO NOT CHANGE without asking sales.
#
# (No other documentation exists. The comments below are the original ones.)

use strict;
use warnings;
use Exporter 'import';

our @EXPORT_OK = qw(calculate);

# counts come from the old CSV import, sometimes as "1,234"
sub _num {
    my ($v) = @_;
    return 0 unless defined $v;
    no warnings 'numeric';
    return $v + 0;
}

sub calculate {
    my (%args) = @_;

    my $views    = _num($args{views});
    my $likes    = _num($args{likes});
    my $dislikes = _num($args{dislikes});
    my $age      = $args{age_hours} // 0;
    $age = 0 if $age < 0;

    # bots
    $likes = $views if $likes > $views;

    # ticket #4471
    my $weight = $dislikes > $likes ? 2 : 1;

    my $raw   = ($likes - $dislikes * $weight) / ($views || 1);
    my $score = $raw * log($views + 1) / log(10);

    # fresh
    $score *= 1.5 if $age < 6;

    my $decayed = $score / ($age + 2) ** 1.5 * 100;
    my $rating  = int($decayed * 100) / 100;

    # promo videos never go below 3, see email from M. 12.03.2015
    if (($args{video_id} // '') =~ /^promo_/ && $rating < 3) {
        $rating = 3;
    }

    my $tier = $rating >= 5 ? 'hot' : $rating >= 1 ? 'warm' : 'cold';

    return {
        video_id => $args{video_id},
        rating   => sprintf('%.2f', $rating) + 0,
        tier     => $tier,
    };
}

1;
