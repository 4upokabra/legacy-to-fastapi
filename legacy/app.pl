#!/usr/bin/env perl
# Legacy rating service (Mojolicious::Lite). Runs as is in production.
# The only change made for the migration is the optional ?as_of= parameter:
# a seam that lets the new service be compared at exactly the same moment.
use Mojolicious::Lite -signatures;
use Mojo::Pg;
use FindBin;
use lib "$FindBin::Bin/lib";
use Rating qw(calculate);

helper pg => sub { state $pg = Mojo::Pg->new($ENV{DATABASE_URL}) };

my $AGE = 'floor(extract(epoch from (coalesce(?::timestamptz, now()) - published_at)) / 3600)';

get '/health' => sub ($c) { $c->render(json => {status => 'ok'}) };

get '/rating/:video_id' => sub ($c) {
    my $row = $c->pg->db->query(
        "SELECT id, views, likes, dislikes, $AGE AS age_hours FROM videos WHERE id = ?",
        $c->param('as_of'), $c->param('video_id'),
    )->hash;
    $c->res->headers->header('X-Served-By' => 'legacy');
    return $c->render(json => {error => 'not found'}, status => 404) unless $row;
    my $r = calculate(
        video_id  => $row->{id},
        views     => $row->{views},
        likes     => $row->{likes},
        dislikes  => $row->{dislikes},
        age_hours => $row->{age_hours},
    );
    $c->render(json => $r);
};

post '/ratings/recalculate' => sub ($c) {
    my $db = $c->pg->db;
    my $tx = $db->begin;
    my ($updated, $skipped) = (0, 0);
    my $rows = $db->query(
        "SELECT id, views, likes, dislikes, $AGE AS age_hours FROM videos", $c->param('as_of'),
    )->hashes;
    for my $row (@$rows) {
        my $r = eval {
            calculate(
                video_id  => $row->{id},
                views     => $row->{views},
                likes     => $row->{likes},
                dislikes  => $row->{dislikes},
                age_hours => $row->{age_hours},
            );
        };
        unless ($r) { $skipped++; next; }
        $db->query(
            'INSERT INTO legacy_ratings (video_id, rating, tier, updated_at) VALUES (?, ?, ?, now())
             ON CONFLICT (video_id) DO UPDATE
             SET rating = EXCLUDED.rating, tier = EXCLUDED.tier, updated_at = now()',
            $r->{video_id}, $r->{rating}, $r->{tier},
        );
        $updated++;
    }
    $tx->commit;
    $c->render(json => {updated => $updated, skipped => $skipped});
};

app->start;
