# Verbatim legacy meshing procedure from the user-designated Screwmesh.tcl.
# External meshopt_sold.py and inpclean.bat remain caller-provided runtime resources.
proc ::Screwmesh::ScrewMesh {comp file_path} {
  *createstringarray 3 "pars: post_cln fix_comp_bdr tet_clps='0.100000,1.000000,0'" "tet: 355 1.3 -1 0 0.8 0 0" "2d: 1 0 1 $::Screwmesh::meshSize $::Screwmesh::meshMinSize 30 1"
  *createmark solids 1 "by collector name" $comp
  *tetmesh solids 1 1 elements 0 -1 1 3

  *createstringarray 2 "HMMATCOMMENTS_XML" "EXPORTIDS_SKIP"
  *allsuppressoutput 1
  *createmark comps 1 $comp
  *marksuppressoutput comps 1 0
  hm_answernext yes
  *feoutputwithdata "$::Screwmesh::template/feoutput/abaqus/explicit" $file_path/temp.inp 0 0 2 1 2
  *allsuppressoutput 0

  *createmark elements 1 "by collector name" $comp
  *deletemark elements 1

  set batstr "\"$::Screwmesh::simpath\" -auto \"$file_path\\meshopt_sold.py\" \"$file_path/temp.inp\" \"$file_path/temp.inp\" \"$::Screwmesh::collapse\" \"$::Screwmesh::meshMinSize\" -nographics"

  set file_handle [open "$file_path\\meshopt_sold.bat" "w"]
  puts $file_handle $batstr
  close $file_handle

  exec $file_path\\meshopt_sold.bat
  exec $file_path\\inpclean.bat
  exec $file_path\\inpclean.bat

  *displayimporterrors 0
  *createstringarray 8 "Abaqus " "Explicit " "LOADCOLS_DISPLAY_SKIP " "SYSTCOLS_DISPLAY_SKIP " \
  "PRIMITIVES_DISPLAY_SKIP " "CROSSSECTION_DISPLAY_SKIP " "CONTACTSURF_DISPLAY_SKIP " \
  "IMPORT_MATERIAL_METADATA "
  *feinputwithdata2 "\#abaqus\\abaqus" $file_path/temp.inp 0 0 0 0 0 1 8 1 0
  *displayimporterrors 1

  set last_element [lindex [hm_entitylist comps name] end]
  *isolateonlyentity comps "by name" "$last_element"
  *createmark elements 1 "by config type" 1 tria3
  set len2d [hm_marklength elems 1]

  set maxele 0
  catch {*createmark elems 1 "by collector name" "$last_element"
  *createmark elems 1 [hm_getelemcheckelems 1 3 maxlength max]
  set maxele [lindex [hm_getelemcheckvalues 1 3 maxlength] 1]}
  return [list $len2d $maxele]}
