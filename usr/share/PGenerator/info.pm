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
#                Device Info                  #
###############################################
sub device_info (@) {
 my $cmd = "";
 mkdir("$info_dir") if (!-d "$info_dir");
 &remove_files($info_dir,"\.info\$");
 my ($pass,$next_scan,$found)=(0,0,1);
 while(1) {
  # The WiFi scan is a root helper that scans on the air and waits
  # $wifi_scan_wait seconds: every $info_wifi_scan_every passes, or when its
  # answer is missing (a client would then wait for a live scan). A pass
  # without it sleeps those seconds, so the other answers keep their pace.
  my $scan=($pass >= $next_scan || !-f "$info_dir/GET_WIFI_NET.info") ? 1 : 0;
  foreach $cmd (@list_info_cmd) {
   next if($cmd eq "GET_WIFI_NET" && !$scan);
   $response=&write_info($cmd);
   next if($cmd ne "GET_WIFI_NET");
   # No network, or a failed scan ("FAIL"): once more in the next pass.
   my $was=$found;
   $found=($response ne "" && $response ne "RkFJTA==") ? 1 : 0;
   $next_scan=$pass+(($was && !$found) ? 1 : $info_wifi_scan_every);
  }
  $pass++;
  sleep($sleep_info+($scan ? 0 : $wifi_scan_wait));
 }
}

###############################################
#                Write Info                   #
###############################################
sub write_info (@) {
 my $cmd=shift;
 my $response = "";
 # mkdir
 mkdir("$info_dir") if (!-d "$info_dir");
 # Get PGeneric Conf
 if($cmd eq "GET_PGENERATOR_CONF_ALL") {
  foreach my $key (keys(%pgenerator_conf)) {
   my $value=$pgenerator_conf{$key};
   # The cache answers GET_PGENERATOR_CONF_<KEY> directly, so it must hold
   # what the uncached path sends: MIN_LUMA in 1.6 wire units, not nits.
   $value=&pg_min_luma_cmd_nits_to_wire($value) if($key eq "min_luma");
   &write_file_info("GET_PGENERATOR_CONF_".uc($key),$value);
  }
 }
 # Get Generic
 if($cmd eq "GET_IP_MAC_ALL") {
  &remove_files("$info_dir","GET_IP\-.*\.info\$");
  &remove_files("$info_dir","GET_MAC\-.*\.info\$");
  foreach my $interface (keys %info_var) {
   &write_file_info("GET_IP-$interface",$info_var{$interface}{addr});
   &write_file_info("GET_MAC-$interface",$info_var{$interface}{mac});
  }
 }
 $response=&get_cmd_generic($cmd);
 # Write
 &write_file_info($cmd,$response);
 # Return
 return $response;
}

###############################################
#            Write File Info                  #
###############################################
sub write_file_info(@) {
 my $cmd = shift;
 my $response = shift;
 &write_file("$info_dir/$cmd.info.tmp","$info_dir/$cmd.info","$response"); 
}

return 1;
