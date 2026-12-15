"""Generate an analytic AP214 box, not a tessellated/faceted approximation."""
import math
from pathlib import Path


def make_box(path: Path):
    lines = []
    def add(value):
        index = len(lines) + 1
        lines.append(f"#{index}={value};")
        return index
    def ref(index):
        return f"#{index}"
    def refs(indices):
        return "(" + ",".join(ref(i) for i in indices) + ")"
    length = add("(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.))")
    angle = add("(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.))")
    solid_angle = add("(NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT())")
    uncertainty = add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-6),#{length},'distance_accuracy_value','confusion')")
    context = add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{uncertainty})) GLOBAL_UNIT_ASSIGNED_CONTEXT((#{length},#{angle},#{solid_angle})) REPRESENTATION_CONTEXT('',''))")
    xyz = [(0.,0.,0.),(2.,0.,0.),(2.,1.5,0.),(0.,1.5,0.),(0.,0.,0.8),(2.,0.,0.8),(2.,1.5,0.8),(0.,1.5,0.8)]
    points = [add("CARTESIAN_POINT('',(" + ",".join(f"{v:.8f}" for v in p) + "))") for p in xyz]
    vertices = [add(f"VERTEX_POINT('',#{p})") for p in points]
    polygons = [[0,3,2,1],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]]
    normals = [(0.,0.,-1.),(0.,0.,1.),(0.,-1.,0.),(1.,0.,0.),(0.,1.,0.),(-1.,0.,0.)]
    edges = {}
    for poly in polygons:
        for a, b in zip(poly, poly[1:] + poly[:1]):
            key = tuple(sorted((a,b)))
            if key in edges:
                continue
            a, b = key
            delta = tuple(y-x for x,y in zip(xyz[a], xyz[b]))
            distance = math.sqrt(sum(v*v for v in delta))
            direction = add("DIRECTION('',(" + ",".join(str(v/distance) for v in delta) + "))")
            vector = add(f"VECTOR('',#{direction},{distance})")
            curve = add(f"LINE('',#{points[a]},#{vector})")
            edges[key] = add(f"EDGE_CURVE('',#{vertices[a]},#{vertices[b]},#{curve},.T.)")
    faces = []
    for poly, normal in zip(polygons, normals):
        oriented = []
        for a, b in zip(poly, poly[1:] + poly[:1]):
            edge = edges[tuple(sorted((a,b)))]
            oriented.append(add(f"ORIENTED_EDGE('',*,*,#{edge},{'.T.' if a < b else '.F.'})"))
        loop = add("EDGE_LOOP(''," + refs(oriented) + ")")
        bound = add(f"FACE_OUTER_BOUND('',#{loop},.T.)")
        axis = add("DIRECTION('',(" + ",".join(str(v) for v in normal) + "))")
        delta = tuple(y-x for x,y in zip(xyz[poly[0]], xyz[poly[1]]))
        reference = add("DIRECTION('',(" + ",".join(str(v) for v in delta) + "))")
        placement = add(f"AXIS2_PLACEMENT_3D('',#{points[poly[0]]},#{axis},#{reference})")
        plane = add(f"PLANE('',#{placement})")
        faces.append(add(f"ADVANCED_FACE('',(#{bound}),#{plane},.T.)"))
    shell = add("CLOSED_SHELL('cube'," + refs(faces) + ")")
    brep = add(f"MANIFOLD_SOLID_BREP('cube',#{shell})")
    representation = add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('cube',(#{brep}),#{context})")
    application = add("APPLICATION_CONTEXT('automotive_design')")
    add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{application})")
    product_context = add(f"PRODUCT_CONTEXT('',#{application},'mechanical')")
    product = add(f"PRODUCT('cube','cube','',({ref(product_context)}))")
    formation = add(f"PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE('','',#{product},.NOT_KNOWN.)")
    definition_context = add(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{application},'design')")
    definition = add(f"PRODUCT_DEFINITION('design','',#{formation},#{definition_context})")
    shape = add(f"PRODUCT_DEFINITION_SHAPE('','',#{definition})")
    add(f"SHAPE_DEFINITION_REPRESENTATION(#{shape},#{representation})")
    header = "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('Tet Mesh Opt analytic box'),'2;1');\nFILE_NAME('cube.step','2026-11-14T00:00:00',(''),(''),'Tet Mesh Opt','Tet Mesh Opt','');\nFILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\nENDSEC;\nDATA;\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "\n".join(lines) + "\nENDSEC;\nEND-ISO-10303-21;\n", encoding="ascii")
    return path


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    print(make_box(root / ".runtime/verification/cube.step"))
