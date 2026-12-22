#
# Copyright (c) 2017-2018 Biasiotto Riccardo
# 
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
# 
# See the File README and COPYING for more detail about License
#

###############################################
#            Socket Create Function           #
###############################################
sub create_socket(@){
 my $ip = shift;
 my $port = shift;
 my $timeout = shift;
 my $receive_banner = shift;
 my $socket = "";
 $socket = new IO::Socket::INET (
  PeerHost => $ip,
  PeerPort => $port,
  Timeout => $timeout,
  Proto => 'tcp',
 ) || die "Error";
 if($receive_banner) {
  $socket->recv($banner, 1024);
  $banner=&remove_char($banner);
 }
 return $socket;
}

###############################################
#                LightSpace Connect           #
###############################################
sub lightspace_connect() {
 my ($ip,$port)=@_;
 my $socket=eval { &create_socket($ip,$port,$timeout_client,0) };
 if(!$socket) {
  &log("LightSpace: cannot connect to $ip:$port");
  return;
 }
 $calibration_client_ip=$ip;
 $calibration_client_software="LightSpace";
 $calibration_dialed="LightSpace|$ip";
 my $select=IO::Select->new($socket);
 my $buffer="";
 my $drawn=0;
 local $SIG{PIPE}="IGNORE";
 while(1) {
  if(!$select->can_read($timeout_client)) {
   last if(!defined $socket->send("Command:IsAlive") || !$select->can_read($timeout_client));
  }
  my $chunk;
  last if(!defined $socket->recv($chunk,8192) || $chunk eq "");
  $buffer.=$chunk;
  # ColourSpace prefixes each XML document with its byte count. Older
  # clients also send bare XML and keepalives. Frame on the root tags,
  # retaining a split opening tag and recovering at the next document.
  my ($open,$close)=("<calibration>","</calibration>");
  while(1) {
   my $start=index($buffer,$open);
   if($start<0) {
    $buffer=substr($buffer,1-length($open)) if(length($buffer)>=length($open));
    last;
   }
   substr($buffer,0,$start,"") if($start);
   my $end=index($buffer,$close);
   my $next=index($buffer,$open,length($open));
   if($next>=0 && ($end<0 || $next<$end)) {
    substr($buffer,0,$next,"");
    next;
   }
   if($end<0) {
    last if(length($buffer)<=65536);
    substr($buffer,0,length($open),"");
    next;
   }
   my $xml=substr($buffer,0,$end+length($close),"");
   my $ok=eval { length($xml)<=65536 ? &lightspace_patch($xml) : undef };
   &log("LightSpace: invalid or unsupported calibration patch") unless(defined $ok);
   $drawn=1 if($ok);
  }
 }
 $socket->close();
 return $drawn;
}

sub lightspace_color (@) {
 my ($rect)=@_;
 return if(ref($rect) ne "HASH");
 my $col=exists($rect->{colex}) ? $rect->{colex} : $rect->{color};
 return if(ref($col) ne "HASH");
 my $bits=$col->{bits} // 8;
 return if($bits!~/\A(?:8|10|12)\z/);
 my @rgb=@$col{qw(red green blue)};
 for(@rgb) { return if(!defined || !/\A[0-9]{1,4}\z/ || $_ >= (1 << $bits)); }
 return ($bits,@rgb);
}

sub lightspace_patch (@) {
 my ($xml)=@_;
 my $doc=XMLin($xml,ForceArray=>0,KeyAttr=>[]);
 my $rects=$doc->{shapes}{rectangle};
 my @rect=ref($rects) eq "ARRAY" ? @$rects : ($rects);
 return unless(@rect==1 || @rect==2);
 my $fg=pop @rect;
 my ($bits,@rgb)=&lightspace_color($fg);
 return unless($bits);
 my $bg=$bg_default;
 if(@rect) {
  my ($bg_bits,@bg)=&lightspace_color($rect[0]);
  return unless($bg_bits);
  # Legacy backgrounds may only have an 8-bit color alongside a finer patch.
  $bg=join(",",map { &round_val($_*((1<<$bits)-1)/((1<<$bg_bits)-1)) } @bg);
 }
 my $geo=$fg->{geometry} // {x=>0,y=>0,cx=>1,cy=>1};
 my @coords=@$geo{qw(x y cx cy)};
 for(@coords) {
  return if(!defined || !/\A-?(?:[0-9]+(?:[.,][0-9]*)?|[.,][0-9]+)\z/);
  tr/,/./;
 }
 my ($x,$y,$cx,$cy)=@coords;
 # ColourSpace sends (-0.5,-0.5) on its full-screen black/off frame.
 ($x,$y)=(0,0) if($cx==1 && $cy==1 && $x==-0.5 && $y==-0.5);
 return if($cx<=0 || $cy<=0 || $cx>1 || $cy>1 || $x<0 || $y<0 || $x>=1 || $y>=1);
 my ($w,$h)=(&round_val($cx*$w_s),&round_val($cy*$h_s));
 my ($left,$top)=(&round_val($x*$w_s),&round_val($y*$h_s));
 return if(!$w || !$h || $left>=$w_s || $top>=$h_s ||
           $left+$w>$w_s+1 || $top+$h>$h_s+1);
 # Position and extent can round up by one pixel at the far edge.
 $left=$w_s-$w if($left+$w>$w_s);
 $top=$h_s-$h if($top+$h>$h_s);
 my $rgb=&lut(join(",",@rgb));
 if($rgb!~/\A[0-9]+,[0-9]+,[0-9]+\z/ || grep { $_ >= (1<<$bits) } split(",",$rgb)) {
  &log("LightSpace: LUT result outside the patch code range");
  return 0;
 }
 if((my $why=&signal_patches_refused()) ne "") {
  &log("LightSpace: settings refused: $why");
  return 0;
 }
 # Dolby Vision owns its transport range. Requesting Full on every
 # LLDV patch would restart the renderer only to restore Limited.
 if(!&legacy_external_dv_active()) {
  &apply_source_rgb_quant_range("lightspace",2);
  if($pgenerator_conf{"rgb_quant_range"} ne "2" || $rgb_quant_range_source ne "lightspace") {
   &log("LightSpace: cannot apply Full range");
   return 0;
  }
 }
 # As for Resolve, the XML describes code precision. Keep the output
 # depth set in the dashboard and let the renderer map finer codes.
 &sync_pattern_bits_default();
 my ($draw,$source_max)=("RECTANGLE".$bits."bit",0);
 if(&legacy_external_dv_source_max()==4095) {
  ($draw,$rgb,$bg,$source_max)=&legacy_external_prepare_dv_pattern($draw,$rgb,$bg,$bits);
 } elsif(&legacy_external_dv_active()) {
  # LLDV bypasses the renderer's SOURCE_MAX conversion. Map Full codes
  # once to its 10-bit surface, including the background.
  my ($black,$span)=&effective_rgb_quant_range()==1 ? (64,876) : (0,1023);
  my $max=(1<<$bits)-1;
  for my $triplet ($rgb,$bg) {
   $triplet=join(",",map { $black+&round_val($_*$span/$max) } split(",",$triplet));
  }
  $draw="RECTANGLE10bit";
 } elsif($bits>$bits_default) {
  ($draw,$source_max)=("RECTANGLE",(1<<$bits)-1);
 }
 # The renderer has a single reload marker. Wait for the flip before the
 # next document in a TCP burst can overwrite this patch.
 my @before=&pitpg_presented();
 my $written=&pitpg_monotonic_us();
 return 0 unless(&create_pattern_file($draw,"$w,$h",100,$rgb,$bg,"$left,$top","","",1,"lightspace","",$source_max));
 my (undef,$shown)=&pitpg_wait_presented($written,@before);
 return $shown;
}

return 1;
