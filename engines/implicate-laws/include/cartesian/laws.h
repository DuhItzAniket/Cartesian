/* Laws from data: a ranked list of formulas for a trajectory, a field, points of a function or of a curve.
 *
 * C interface of the C++ engine. The method and its reference in Python are in research-ai/cartesian_ai/hybrid.py; both read the
 * same state file, which hybrid_state.py trains. No external libraries, no threads, no global state: a state may be used by
 * several threads at once, a result belongs to its caller.
 *
 * Functions that return a pointer return NULL on failure and write a message to `error` (always terminated, may be NULL).
 * A cancelled call returns NULL with the message "cancelled".
 */
#ifndef CARTESIAN_LAWS_H
#define CARTESIAN_LAWS_H

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct cartesian_laws_state cartesian_laws_state;
typedef struct cartesian_laws_result cartesian_laws_result;

/* Called between fits with the share of the work that is done, from 0 to 1. Return 0 to cancel. */
typedef int (*cartesian_laws_progress)(double done, void* user);

typedef struct {
    int keep;                /* laws in the result; 0: 10 */
    double weight;           /* of the proposals, in [0, 1); used only if there are proposals */
    double rounding;         /* standard deviation of the rounding of the data; 0: 5 decimals, as in the corpora */
    const char* proposals;   /* NULL, or lines written by hybrid.proposal_lines in Python */
    cartesian_laws_progress progress; /* may be NULL */
    void* user;
} cartesian_laws_options;

typedef struct {
    const char* structure;   /* name of the structure, C for a constant */
    const char* origin;      /* training, terms, library or proposal */
    const char* formula;     /* with the constants of the fit */
    double score;            /* J: smaller is better; only differences have a meaning */
    double misfit;           /* field: unexplained fraction; otherwise root mean square residual in the units of the data */
    double log_prior;
    const double* constants;
    int constant_count;
    int proposed;            /* 1 if a proposal named this structure */
} cartesian_law;

/* Fills in the defaults: 10 laws, weight 1/2, rounding of 5 decimals, no proposals. */
void cartesian_laws_defaults(cartesian_laws_options* options);

cartesian_laws_state* cartesian_laws_state_read(const char* text, size_t size, char* error, size_t error_size);
void cartesian_laws_state_free(cartesian_laws_state* state);

/* Positions q and momenta p at increasing times t: H = p^2/2 + V(q). */
cartesian_laws_result* cartesian_laws_trajectory(const cartesian_laws_state* state, int n, const double* t, const double* q, const double* p,
                                                 const cartesian_laws_options* options, char* error, size_t error_size);

/* u on a grid: values[row * nx + column], rows in time, columns in space, at least 33 of each. */
cartesian_laws_result* cartesian_laws_field(const cartesian_laws_state* state, int nt, int nx, double dt, double dx, const double* values,
                                            const cartesian_laws_options* options, char* error, size_t error_size);

/* The field of a corpus record: an 8-bit image without scale and n points (x, t, u) that give the window and the scale. */
cartesian_laws_result* cartesian_laws_raster_field(const cartesian_laws_state* state, int nt, int nx, const unsigned char* raster, int n,
                                                   const double* xtu, const cartesian_laws_options* options, char* error, size_t error_size);

/* kind "function": y = f(x); "derivative": y = f(x), the answer is f'(x); "curve": points on F(x, y) = 0. In the units of the corpora. */
cartesian_laws_result* cartesian_laws_points(const cartesian_laws_state* state, const char* kind, int n, const double* x, const double* y,
                                             const cartesian_laws_options* options, char* error, size_t error_size);

/* Measured pairs in any units and order, with any spacing. sigma: standard uncertainties of y, or NULL if unknown. */
cartesian_laws_result* cartesian_laws_measured(const cartesian_laws_state* state, int n, const double* x, const double* y, const double* sigma,
                                               const cartesian_laws_options* options, char* error, size_t error_size);

int cartesian_laws_count(const cartesian_laws_result* result);
/* Returns 1 and fills `law`; its pointers live as long as the result. 0 if there is no law with this index. */
int cartesian_laws_get(const cartesian_laws_result* result, int index, cartesian_law* law);
/* Number of laws that the data do not separate from the best, the best included. */
int cartesian_laws_close(const cartesian_laws_result* result);
/* A sentence for the user if the first laws cannot be told apart, or if none could be fitted; otherwise "". */
const char* cartesian_laws_notice(const cartesian_laws_result* result);
/* The variable of the laws is x - offset. Not zero only for measured pairs far from zero, such as years. */
double cartesian_laws_offset(const cartesian_laws_result* result);
int cartesian_laws_fitted(const cartesian_laws_result* result);
int cartesian_laws_unused_proposals(const cartesian_laws_result* result);
/* The whole result as one line of JSON. */
const char* cartesian_laws_json(const cartesian_laws_result* result);
void cartesian_laws_result_free(cartesian_laws_result* result);

#ifdef __cplusplus
}
#endif

#endif
